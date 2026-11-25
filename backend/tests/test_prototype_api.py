import asyncio
import csv
import io
from datetime import datetime, timezone

import httpx
import jwt
from sqlalchemy import select

from app.main import app
from app.models.db import User, initialize_db, session_scope
from app.services.demo import PASSWORD, seed_demo
from app.services.field_advice import weather as weather_service
from app.services.weather import Weather
from app.core.advisory import ForecastDay


def test_seeded_prototype_workflow(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'demo.sqlite'}")
    monkeypatch.setenv("JWT_SECRET", "test-only-key-not-for-use-outside-this-test")
    initialize_db()
    with session_scope() as database:
        seed_demo(database)
        seed_demo(database)
        farmer = database.scalar(select(User).where(User.email == "farmer@demo.pk"))
        assert farmer.password_hash.startswith("$2")
        assert PASSWORD not in farmer.password_hash

    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            async def login(email):
                response = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
                assert response.status_code == 200, response.text
                return {"Authorization": f"Bearer {response.json()['access_token']}"}

            assert (await client.get("/fields")).status_code == 401
            wrong = await client.post("/auth/login", json={
                "email": "farmer@demo.pk", "password": "wrong password",
            })
            assert wrong.status_code == 401
            farmer = await login("farmer@demo.pk")
            officer = await login("officer@demo.pk")
            admin = await login("admin@demo.pk")
            for unauthorized_role in (farmer, officer):
                assert (await client.get("/admin/overview", headers=unauthorized_role)).status_code == 403
            overview = (await client.get("/admin/overview", headers=admin)).json()
            assert overview["data_label"] == "DEMO DATA"
            assert overview["orchard_count"] == 4
            assert overview["reading_count"] == 120
            assert overview["last_reading_at"]
            assert len(overview["users"]) == 4
            assert all(set(user) == {"id", "email", "role"} for user in overview["users"])
            new_user = await client.post("/admin/users", headers=admin, json={
                "email": "new-farmer@demo.pk", "password": PASSWORD, "role": "farmer",
            })
            assert new_user.status_code == 201
            assert (await client.get("/auth/me", headers=farmer)).json()["role"] == "farmer"
            forged = jwt.encode({"sub": "admin@demo.pk", "iat": 1, "exp": 9999999999},
                                "wrong-test-key-longer-than-thirty-two-bytes", algorithm="HS256")
            assert (await client.get("/fields", headers={
                "Authorization": f"Bearer {forged}",
            })).status_code == 401
            own = (await client.get("/fields", headers=farmer)).json()
            all_fields = (await client.get("/fields", headers=officer)).json()
            assert len(own) == 2
            assert len(all_fields) == 4
            assert (await client.get("/orchard-setup/options", headers=farmer)).status_code == 403
            setup = (await client.get("/orchard-setup/options", headers=officer)).json()
            assert any(user["id"] == own[0]["owner_id"] for user in setup["farmers"])
            foreign = next(field["id"] for field in all_fields if field not in own)
            for suffix in ("", "/history", "/advisory", "/weather", "/compare", "/report.csv"):
                assert (await client.get(f"/fields/{foreign}{suffix}", headers=farmer)).status_code == 404
            own_url = f"/fields/{own[0]['id']}"
            weather = (await client.get(f"{own_url}/weather", headers=farmer)).json()
            assert weather["data_label"] == "DEMO DATA"
            assert weather["payload"]["current"]["temperature_2m"] == 25
            assert weather["forecast_kind"] == "standard"
            history = (await client.get(f"{own_url}/history", headers=farmer)).json()
            assert sum(event["kind"] == "reading" for event in history) == 30
            assert {event["data_label"] for event in history} == {"DEMO DATA"}
            created = await client.post("/fields", headers=farmer, json={
                "name": "Demo test field", "orchard_age": "medium", "soil_type": "loam",
                "irrigation_method": "drip", "area_acres": 1, "pump_discharge_lps": 20,
            })
            assert created.status_code == 201
            field_id = created.json()["id"]
            profile = {key: value for key, value in created.json().items() if key not in ("id", "data_source", "data_label")}
            assert (await client.put(f"/fields/{field_id}", headers=farmer, json=profile)).status_code == 403
            edited = await client.put(f"/fields/{field_id}", headers=officer,
                                      json={**profile, "pump_discharge_lps": 25})
            assert edited.status_code == 200
            assert edited.json()["pump_discharge_lps"] == 25
            reading = await client.post("/sensors/readings", headers=farmer, json={
                "field_id": field_id, "timestamp": datetime.now(timezone.utc).isoformat(),
                "moisture_15cm": 0.13, "moisture_30cm": 0.14, "soil_temp_c": 27,
                "air_temp_c": 30, "humidity_pct": 55,
            })
            assert reading.status_code == 201
            advice = (await client.get(f"/fields/{field_id}/advisory", headers=farmer)).json()
            assert advice["decision"] == "Irrigate now"
            assert advice["litres_per_acre"] > 0 and advice["pump_minutes"] > 0
            assert advice["data_label"] == "DEMO DATA"
            irrigation = await client.post(f"/fields/{field_id}/irrigation", headers=farmer,
                                           json={"runtime_minutes": 2})
            assert irrigation.status_code == 201
            assert irrigation.json()["applied_litres"] == 3000
            assert irrigation.json()["recommended_litres"] == advice["litres_per_acre"]
            after = (await client.get(f"/fields/{field_id}/advisory", headers=farmer)).json()
            assert after["last_irrigation"]["response"] == "awaiting"
            assert after["moisture_source"] == "model"
            assert (await client.post("/admin/reset-demo", headers=officer)).status_code == 403
            assert (await client.post("/admin/reset-demo", headers=admin)).status_code == 200
            accounts = (await client.get("/admin/overview", headers=admin)).json()["users"]
            assert any(account["email"] == "new-farmer@demo.pk" for account in accounts)
            assert (await client.get(f"/fields/{field_id}", headers=farmer)).status_code == 200
            assert (await client.get("/dashboard", headers=farmer)).status_code == 403
            dashboard = (await client.get("/dashboard", headers=officer)).json()
            assert len(dashboard) == 5
            assert all("status" in item and "last_reading_at" in item for item in dashboard)
            assert (await client.post("/simulation/event", headers=farmer, json={
                "event": "hot_dry", "field_id": own[0]["id"],
            })).status_code == 403

            async def simulate(event, orchard=own[0]["id"], **extra):
                response = await client.post("/simulation/event", headers=officer, json={
                    "field_id": orchard, "event": event, **extra,
                })
                assert response.status_code == 200, response.text
                return response.json()

            first = await simulate("rain_forecast")
            assert first["advice"]["decision"] == "Wait: rain expected"
            assert first["advice"]["rain_delays_used"] == 1
            refreshed = (await client.get(f"{own_url}/advisory", headers=farmer)).json()
            assert refreshed["decision"] == "Wait: rain expected"
            second = await simulate("rain_forecast")
            assert second["advice"]["decision"] == "Irrigate now"
            assert second["advice"]["rain_delays_used"] == 1
            missed = await simulate("rain_missed")
            assert missed["advice"]["decision"] == "Irrigate now"
            assert "forecast rain did not arrive" in missed["reaction"]
            await simulate("reset")
            heat = await simulate("heat_wave")
            assert "Heat stress forecast" in heat["advice"]["alerts"]
            assert heat["advice"]["decision"] == "Irrigate now"
            heat_weather = (await client.get(f"{own_url}/weather", headers=farmer)).json()
            assert heat_weather["forecast_kind"] == "scenario"
            assert heat_weather["forecast"][0]["tmax_c"] == 44
            original_weather = weather_service.get
            with monkeypatch.context() as patch:
                patch.setattr(weather_service, "get", lambda *, demo=True, **location:
                              original_weather(**location) if demo else
                              Weather((ForecastDay(2, 0, 25), ForecastDay(2, 0, 25)), {}, "live"))
                preview = (await client.get(f"{own_url}/advisory?weather_source=live", headers=farmer)).json()
            assert preview["preview"] and preview["forecast_source"] == "live"
            assert preview["data_label"] == "DEMO DATA"
            assert preview["decision"] == "Wait"
            assert (await client.get(f"{own_url}/advisory", headers=farmer)).json()["decision"] == "Irrigate now"
            hot = await simulate("hot_dry")
            assert hot["advice"]["decision"] == "Irrigate now"
            fault = await simulate("sensor_fault", fault="dropout")
            assert any("Missing sensor data" in alert for alert in fault["advice"]["alerts"])
            soil = await simulate("soil_changes")
            assert soil["field"]["soil_type"] != own[0]["soil_type"]
            calibration = soil["advice"]["calibration"]
            assert calibration["new_threshold"] > calibration["old_threshold"]
            assert calibration["after_rmse"] < calibration["before_rmse"]
            assert soil["advice"]["threshold"] == calibration["new_threshold"]
            comparison = (await client.get(f"{own_url}/compare", headers=farmer)).json()
            assert comparison["data_label"] == "DEMO DATA"
            assert comparison["test_days"] == len(comparison["points"])
            report = await client.get(f"{own_url}/report.csv", headers=farmer)
            assert report.status_code == 200
            assert report.headers["content-disposition"] == f'attachment; filename="orchard-{own[0]["id"]}.csv"'
            rows = list(csv.DictReader(io.StringIO(report.content.decode("utf-8-sig"))))
            assert {row["kind"] for row in rows} >= {"reading", "advisory", "irrigation", "notification"}
            assert {row["data_label"] for row in rows} == {"DEMO DATA"}
            filtered = await client.get(f"{own_url}/report.csv?from=2000-01-01&to=2000-01-01", headers=farmer)
            assert len(filtered.content.decode("utf-8-sig").splitlines()) == 1
            invalid = await client.get(f"{own_url}/report.csv?from=2026-11-25&to=2026-11-24", headers=farmer)
            assert invalid.status_code == 422
            await simulate("rain", amount_mm=5)
            await simulate("irrigation", amount_mm=5)
            await simulate("soil_preset", preset="clay")
            await simulate("orchard_age", age="young")
            await simulate("advance_day")
            clogged = await simulate("clogged", orchard=own[1]["id"])
            assert "little effect" in clogged["reaction"]
            restored = await simulate("reset")
            assert restored["field"]["soil_type"] == own[0]["soil_type"]
            restored_history = (await client.get(f"{own_url}/history", headers=farmer)).json()
            assert not any(entry.get("simulation") for entry in restored_history)
            notes = (await client.get("/notifications", headers=farmer)).json()
            assert notes and all(not note["read"] for note in notes)
            alert_id = notes[0]["id"]
            assert (await client.post(f"/notifications/{alert_id}/read", headers=officer)).status_code == 404
            assert (await client.post(f"/notifications/{alert_id}/read", headers=farmer)).json()["read"]
            assert (await client.get("/notifications", headers=farmer)).json()[0]["read"]
            await simulate("sensor_tick")
            recent = (await client.get(f"{own_url}/history?limit=2", headers=farmer)).json()
            assert len(recent) == 2
            assert {item["kind"] for item in recent} == {"reading", "advisory"}
            assert (await client.get("/notifications", headers=farmer)).json() == [
                {**note, "read": True} if note["id"] == alert_id else note for note in notes
            ]

            # Use the same demo orchard to verify both inputs affect the decision.
            rain_plan = await simulate("rain_forecast", orchard=field_id)
            assert rain_plan["advice"]["decision"] == "Wait: rain expected"
            missed_plan = await simulate("rain_missed", orchard=field_id)
            assert missed_plan["advice"]["decision"] == "Irrigate now"
            recommended = missed_plan["advice"]["litres_per_acre"]
            assert recommended > 0  # The test orchard is one acre.
            watering = await client.post(f"/fields/{field_id}/irrigation", headers=farmer,
                                         json={"litres": recommended})
            assert watering.status_code == 201
            assert watering.json()["affects_balance"]
            assert watering.json()["depletion_mm"] < 1e-9
            post_irrigation = (await client.get(f"/fields/{field_id}/advisory", headers=farmer)).json()
            assert post_irrigation["decision"] == "Wait"
            assert post_irrigation["rain_delays_used"] == 0
            assert post_irrigation["last_irrigation"]["applied_litres"] == recommended

            for email in ("farmer@demo.pk", "missing@example.com"):
                result = await client.post("/auth/recovery", json={"email": email})
                assert result.json() == {"status": "received"}
            recovery = (await client.get("/admin/overview", headers=admin)).json()["recovery_requests"]
            assert len(recovery) == 1
            reset_path = f"/admin/recovery/{recovery[0]['id']}"
            replacement = {"password": "DemoNew@1234"}
            assert (await client.post(reset_path, headers=officer, json=replacement)).status_code == 403
            assert (await client.post(reset_path, headers=admin, json=replacement)).status_code == 200
            assert (await client.get("/auth/me", headers=farmer)).status_code == 401
            assert (await client.post(reset_path, headers=admin, json=replacement)).status_code == 404
            changed = await client.post("/auth/password", headers=officer, json={
                "current_password": PASSWORD, "password": "OfficerNew@1234",
            })
            assert changed.status_code == 200
            assert (await client.get("/auth/me", headers=officer)).status_code == 401

    asyncio.run(exercise())

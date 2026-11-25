import asyncio
from datetime import datetime, timezone

import httpx
import jwt
from sqlalchemy import select

from app.main import app
from app.models.db import User, initialize_db, session_scope
from app.services.demo import PASSWORD, seed_demo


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
            foreign = next(field["id"] for field in all_fields if field not in own)
            for suffix in ("", "/history", "/advisory", "/weather"):
                assert (await client.get(f"/fields/{foreign}{suffix}", headers=farmer)).status_code == 404
            own_url = f"/fields/{own[0]['id']}"
            history = (await client.get(f"{own_url}/history", headers=farmer)).json()
            assert sum(event["kind"] == "reading" for event in history) == 30
            assert {event["data_label"] for event in history} == {"DEMO DATA"}
            created = await client.post("/fields", headers=farmer, json={
                "name": "Demo test field", "orchard_age": "medium", "soil_type": "loam",
                "irrigation_method": "drip", "area_acres": 1, "pump_discharge_lps": 20,
            })
            assert created.status_code == 201
            field_id = created.json()["id"]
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
                                           json={"net_mm": 10})
            assert irrigation.status_code == 201
            assert (await client.post("/admin/reset-demo", headers=officer)).status_code == 403
            assert (await client.post("/admin/reset-demo", headers=admin)).status_code == 200
            assert (await client.get(f"/fields/{field_id}", headers=farmer)).status_code == 200

    asyncio.run(exercise())

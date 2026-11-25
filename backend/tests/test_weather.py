import httpx
import pytest

from app.services.weather import WeatherService


def test_demo_is_offline_and_labelled():
    def no_network(request):
        pytest.fail(f"Unexpected request to {request.url}")

    with httpx.Client(transport=httpx.MockTransport(no_network)) as client:
        weather = WeatherService(client).get()
    assert weather.data_label == "DEMO DATA"
    assert weather.payload["current"]["temperature_2m"] == 25
    assert weather.forecast[2].effective_rain_mm == pytest.approx(1.6)


def test_live_cache_is_per_location_and_flags_stale_fallback():
    now = 0
    calls = []
    # DEMO DATA used as a test double for the provider response.
    with httpx.Client() as offline_client:
        fixture = WeatherService(offline_client).get().payload
    payload = {key: value for key, value in fixture.items() if key != "data_label"}

    def provider(request):
        calls.append(request.url.params["latitude"])
        assert "et0_fao_evapotranspiration" in request.url.params["hourly"]
        assert "temperature_2m" in request.url.params["current"]
        if now:
            return httpx.Response(503)
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        service = WeatherService(client, clock=lambda: now)
        original = service.get(demo=False)
        assert original.forecast
        assert original.fetched_at is not None
        assert service.get(demo=False) is original
        now = 3600
        stale = service.get(demo=False)
        assert stale.forecast == original.forecast
        assert stale.fetched_at == original.fetched_at
        assert stale.stale
        assert "Stale data" in stale.warning
        missing = service.get(demo=False, latitude=33)
        assert missing.forecast == ()
        assert missing.warning
    assert calls == ["32.0836", "32.0836", "33"]

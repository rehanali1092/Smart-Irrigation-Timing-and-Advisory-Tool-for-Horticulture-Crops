import pytest

from app.core.units import litres_per_acre, pump_minutes
from app.core.water_balance import crop_et, daily_depletion, readily_available_water, root_moisture, total_available_water

# DEMO DATA: synthetic inputs for arithmetic checks.


def test_root_zone_balance():
    taw = total_available_water(0.25, 0.12, 0.60)
    assert taw == pytest.approx(78)
    assert readily_available_water(taw, 0.5) == pytest.approx(39)
    assert crop_et(5, 0.60) == pytest.approx(3)
    assert root_moisture(0.25, 39, 0.60) == pytest.approx(0.185)


@pytest.mark.parametrize(("start", "rain", "irrigation", "expected"),
                         [(30, 2, 5, 27), (30, 20, 20, 0), (77, 0, 0, 78)])
def test_clamped_depletion(start, rain, irrigation, expected):
    assert daily_depletion(start, 4, rain, irrigation, 78) == expected


def test_volume_and_runtime():
    assert litres_per_acre(5) == pytest.approx(20234.3)
    assert pump_minutes(6000, 10) == pytest.approx(10)
    with pytest.raises(ValueError):
        pump_minutes(6000, 0)

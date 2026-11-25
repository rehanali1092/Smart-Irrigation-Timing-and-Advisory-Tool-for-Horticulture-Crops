from app.config import load_config

UNITS = load_config("units")


def litres_per_acre(depth_mm: float) -> float:
    return depth_mm * UNITS["litres_per_mm_acre"]


def pump_minutes(litres: float, discharge_lps: float) -> float:
    if discharge_lps <= 0:
        raise ValueError("Pump discharge must be positive.")
    return litres / discharge_lps / UNITS["seconds_per_minute"]

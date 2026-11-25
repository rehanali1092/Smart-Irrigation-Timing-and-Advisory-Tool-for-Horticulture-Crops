from app.config import load_config

MM_PER_M = load_config("units")["mm_per_m"]


def crop_et(et0_mm: float, kc: float) -> float:
    return et0_mm * kc


def total_available_water(fc: float, wp: float, root_depth_m: float) -> float:
    return (fc - wp) * root_depth_m * MM_PER_M


def readily_available_water(taw_mm: float, fraction: float) -> float:
    return taw_mm * fraction


def daily_depletion(previous_mm: float, etc_mm: float, rain_mm: float,
                    irrigation_mm: float, taw_mm: float) -> float:
    return min(taw_mm, max(0, previous_mm + etc_mm - rain_mm - irrigation_mm))


def root_moisture(fc: float, depletion_mm: float, root_depth_m: float) -> float:
    return fc - depletion_mm / (root_depth_m * MM_PER_M)

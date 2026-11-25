from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares

from app.config import load_config
from app.core.water_balance import MM_PER_M

CONFIG = load_config("adaptive")


@dataclass(frozen=True)
class SoilFit:
    fc: float
    wp: float
    drying: float


def predict_water_balance(fit, moisture, etc, rain, irrigation, depth):
    delta = (rain + irrigation - fit.drying * etc) / (depth * MM_PER_M)
    return np.clip(moisture + delta, fit.wp, fit.fc)


def fit_soil(rows, baseline, depth):
    moisture, etc, rain, irrigation, actual = rows.balance_arrays()
    midpoint = (baseline.fc + baseline.wp) / 2
    margin = CONFIG["moisture_search_margin"]
    lower = [midpoint, max(0, baseline.wp - margin), CONFIG["drying_bounds"][0]]
    upper = [min(1, baseline.fc + margin), midpoint, CONFIG["drying_bounds"][1]]
    starting = np.array([baseline.fc, baseline.wp, baseline.drying])
    scale = np.array(upper) - np.array(lower)

    def residual(values):
        prediction = predict_water_balance(SoilFit(*values), moisture, etc, rain, irrigation, depth)
        regularization = (values - starting) / scale * CONFIG["regularization"]
        return np.concatenate((prediction - actual, regularization))

    return SoilFit(*map(float, least_squares(residual, starting, bounds=(lower, upper)).x))

from dataclasses import dataclass
from pathlib import Path
from random import Random

import joblib
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.core.advisory import CROPS, SOILS
from app.core.water_balance import MM_PER_M
from app.ml.calibration import CONFIG, SoilFit, fit_soil, predict_water_balance
from app.ml.threshold import moisture_threshold, persistent_residual

ARTIFACTS = Path(__file__).resolve().parents[3] / "ml" / "artifacts"


@dataclass(frozen=True)
class DemoSeries:
    # Columns contain start-of-day features and the next day's synthetic moisture.
    values: np.ndarray
    kc: float

    def balance_arrays(self):
        moisture, et0, rain, irrigation, actual = (self.values[:, index] for index in (0, 4, 5, 6, 7))
        return moisture, et0 * self.kc, rain, irrigation, actual

    @property
    def features(self):
        return self.values[:, :-1]

    @property
    def actual(self):
        return self.values[:, -1]


def orchard_settings(crop, age, soil):
    settings = CROPS[crop]
    baseline = SoilFit(SOILS[soil]["fc"], SOILS[soil]["wp"], 1.0)
    return baseline, settings["root_depth_m"], settings["ages"][age]["kc"], settings["depletion_fraction"]


def generate_demo(baseline, depth, kc):
    generator = Random(CONFIG["seed"])
    truth = SoilFit(baseline.fc + CONFIG["fc_offset"], baseline.wp + CONFIG["wp_offset"],
                    CONFIG["drying_multiplier"])
    moisture = truth.fc
    rows = []
    for day in range(CONFIG["demo_days"]):
        et0 = generator.uniform(*CONFIG["et0_mm"])
        air = generator.uniform(*CONFIG["air_temp_c"])
        humidity = generator.uniform(*CONFIG["humidity_pct"])
        rain = CONFIG["rain_mm"] if day % CONFIG["rain_every_days"] == 0 else 0
        irrigation = (truth.fc - truth.wp) * depth * MM_PER_M if day % CONFIG["rewet_every_days"] == 0 else 0
        etc = et0 * kc
        following = float(predict_water_balance(truth, moisture, etc, rain, irrigation, depth))
        rows.append((moisture, air - CONFIG["soil_temperature_offset"], air, humidity,
                     et0, rain, irrigation, following))
        moisture = following
    return DemoSeries(np.array(rows), kc)


def split_series(series):
    split = int(len(series.values) * CONFIG["training_fraction"])
    return DemoSeries(series.values[:split], series.kc), DemoSeries(series.values[split:], series.kc)


def artifact_path(crop, age, soil):
    orchard_settings(crop, age, soil)  # Validate against the local configuration.
    return ARTIFACTS / f"{crop}-{age}-{soil}.joblib"


def train_model(crop, age, soil):
    baseline, depth, kc, _ = orchard_settings(crop, age, soil)
    train, _ = split_series(generate_demo(baseline, depth, kc))
    model = make_pipeline(StandardScaler(), Ridge(alpha=CONFIG["ridge_alpha"]))
    model.fit(train.features, train.actual)
    path = artifact_path(crop, age, soil)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    return path


def predict_balance(fit, series, depth):
    moisture, etc, rain, irrigation, _ = series.balance_arrays()
    return predict_water_balance(fit, moisture, etc, rain, irrigation, depth)


def rmse(actual, predicted):
    return float(np.sqrt(np.mean((actual - predicted) ** 2)))


def compare(crop, age, soil):
    baseline, depth, kc, fraction = orchard_settings(crop, age, soil)
    train, test = split_series(generate_demo(baseline, depth, kc))
    calibrated = fit_soil(train, baseline, depth)
    predictions = {
        "baseline": predict_balance(baseline, test, depth),
        "calibrated": predict_balance(calibrated, test, depth),
    }
    model_path = artifact_path(crop, age, soil)
    if model_path.is_file():
        model = joblib.load(model_path)
        predictions["ml"] = np.clip(model.predict(test.features), 0, 1)
    return {
        "data_label": "DEMO DATA",
        "train_days": len(train.values),
        "test_days": len(test.values),
        "threshold": moisture_threshold(calibrated, fraction),
        "rmse": {name: rmse(test.actual, values) for name, values in predictions.items()},
        "points": [
            {"day": len(train.values) + index + 1, "actual": float(actual),
             **{name: float(values[index]) for name, values in predictions.items()}}
            for index, actual in enumerate(test.actual)
        ],
    }


def calibration_demo(crop, age, soil):
    baseline, depth, kc, fraction = orchard_settings(crop, age, soil)
    train, test = split_series(generate_demo(baseline, depth, kc))
    before_train = predict_balance(baseline, train, depth)
    if not persistent_residual(train.actual, before_train):
        return None
    fitted = fit_soil(train, baseline, depth)
    before = predict_balance(baseline, test, depth)
    after = predict_balance(fitted, test, depth)
    return {
        "old_threshold": moisture_threshold(baseline, fraction),
        "new_threshold": moisture_threshold(fitted, fraction),
        "before_rmse": rmse(test.actual, before), "after_rmse": rmse(test.actual, after),
        "field_capacity": fitted.fc, "wilting_point": fitted.wp, "drying_rate": fitted.drying,
    }

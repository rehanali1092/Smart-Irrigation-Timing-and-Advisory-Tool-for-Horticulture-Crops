from app.core.advisory import CROPS, SOILS
from app.ml.predictor import train_model


if __name__ == "__main__":
    for crop, settings in CROPS.items():
        for age in settings["ages"]:
            for soil in SOILS:
                print(f"DEMO DATA: saved {train_model(crop, age, soil)}")

"""Export the demo Ridge pipeline as a dependency-free C inference header."""

import argparse
from pathlib import Path

import joblib
from app.ml.predictor import ARTIFACTS, artifact_path

FEATURES = (
    "root-zone moisture fraction", "soil temperature °C", "air temperature °C",
    "relative humidity percent", "ET0 mm", "effective rain mm", "net irrigation mm",
)


def export_header(model):
    scaler, ridge = (step for _, step in model.steps)
    weights = ridge.coef_ / scaler.scale_
    offset = float(ridge.intercept_ - weights @ scaler.mean_)
    order = ", ".join(FEATURES)
    coefficients = ", ".join(f"{float(value):.9e}f" for value in weights)
    return f"""/* DEMO DATA: Ridge trained on synthetic measurements.
 * Feature order: {order}.
 */
#ifndef IRRIGATION_MOISTURE_MODEL_H
#define IRRIGATION_MOISTURE_MODEL_H
#define IRRIGATION_FEATURES {len(FEATURES)}
static inline float predict_moisture(const float x[IRRIGATION_FEATURES]) {{
    const float weights[IRRIGATION_FEATURES] = {{ {coefficients} }};
    float prediction = {offset:.9e}f;
    for (int i = 0; i < IRRIGATION_FEATURES; ++i) prediction += x[i] * weights[i];
    if (prediction < 0.0f) return 0.0f;
    if (prediction > 1.0f) return 1.0f;
    return prediction;
}}
#endif
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crop", default="citrus")
    parser.add_argument("--age", default="mature")
    parser.add_argument("--soil", default="loam")
    parser.add_argument("--output", type=Path, default=ARTIFACTS / "moisture_model.h")
    args = parser.parse_args()
    artifact = artifact_path(args.crop, args.age, args.soil)
    if not artifact.is_file():
        parser.error("Model artifact missing. Run PYTHONPATH=backend python ml/train.py first.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(export_header(joblib.load(artifact)), encoding="utf-8")
    print(f"DEMO DATA: wrote {args.output}")

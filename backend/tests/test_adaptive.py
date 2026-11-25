import numpy as np

from app.ml import predictor
from app.ml.threshold import persistent_residual


def test_ridge_artifact_and_chronological_comparison(tmp_path, monkeypatch):
    monkeypatch.setattr(predictor, "ARTIFACTS", tmp_path)
    keys = ("citrus", "mature", "loam")
    baseline, depth, kc, _ = predictor.orchard_settings(*keys)
    generated = predictor.generate_demo(baseline, depth, kc)
    training, held_out = predictor.split_series(generated)
    assert np.array_equal(training.values, generated.values[:len(training.values)])
    assert np.array_equal(held_out.values, generated.values[len(training.values):])
    assert "ml" not in predictor.compare(*keys)["rmse"]
    assert predictor.train_model(*keys).is_file()
    result = predictor.compare(*keys)
    assert result["points"][0]["day"] == len(training.values) + 1
    assert result["rmse"]["ml"] >= 0
    assert result["rmse"]["calibrated"] < result["rmse"]["baseline"]


def test_residual_signal_requires_consecutive_readings():
    assert not persistent_residual([0.2, 0.25, 0.2, 0.25], [0.2] * 4)
    assert persistent_residual([0.25] * 3, [0.2] * 3)

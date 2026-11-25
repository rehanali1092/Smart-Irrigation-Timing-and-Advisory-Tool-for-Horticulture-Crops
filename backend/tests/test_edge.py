import csv
import shutil
import subprocess

import joblib
import pytest

from app.ml import predictor
from edge.collect import ROOT, collect
from ml.export_edge import export_header


def test_edge_csv_validates_and_normalizes():
    with (ROOT / "edge/demo-readings.csv").open() as fixture:
        rows = list(csv.DictReader(fixture))
    normalized = list(collect(rows))
    assert normalized[0]["timestamp"] == "2026-11-25T07:00:00+00:00"
    assert normalized[0]["moisture_30cm"] == 0.21
    assert list(collect(rows, replay=True))[0]["timestamp"] != normalized[0]["timestamp"]
    with pytest.raises(ValueError, match="outside"):
        list(collect([{**rows[0], "humidity_pct": "150"}]))
    with pytest.raises(ValueError, match="without duplicates"):
        list(collect([rows[0], rows[0]]))


def test_c_model_matches_python(tmp_path, monkeypatch):
    compiler = shutil.which("cc")
    if not compiler:
        pytest.skip("C compiler unavailable")
    monkeypatch.setattr(predictor, "ARTIFACTS", tmp_path)
    settings = ("citrus", "mature", "loam")
    model = joblib.load(predictor.train_model(*settings))
    baseline, depth, kc, _ = predictor.orchard_settings(*settings)
    _, held_out = predictor.split_series(predictor.generate_demo(baseline, depth, kc))
    (tmp_path / "model.h").write_text(export_header(model))
    lines = [f'printf("%.9g\\n", predict_moisture((float[]){{{",".join(map(str, row))}}}));'
             for row in held_out.features]
    source = '#include <stdio.h>\n#include "model.h"\nint main(void) {\n' + "\n".join(lines) + "\n}\n"
    executable = tmp_path / "predict"
    subprocess.run([compiler, "-std=c99", "-I", str(tmp_path), "-x", "c", "-", "-o", str(executable)],
                   input=source, text=True, check=True)
    actual = subprocess.check_output([executable], text=True)
    expected = model.predict(held_out.features).clip(0, 1)
    assert [float(value) for value in actual.splitlines()] == pytest.approx(expected, abs=1e-6)

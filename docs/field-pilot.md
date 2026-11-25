# Field pilot checklist

The app is advisory only. Use the demo to show the workflow, then run a real
orchard pilot in observation mode before relying on recommendations.

| Objective | Available now | Evidence still needed |
| --- | --- | --- |
| Soil moisture and environmental monitoring | A simulated sensor stream and a portable edge collector for calibrated CSV input | Connect the selected sensors to the Pi and compare readings with field measurements. |
| Weather and irrigation history in decisions | Offline demo decisions and a live forecast preview that combines Open-Meteo with demo orchard state | Validate weather and recorded irrigation inputs against actual field events. |
| Raspberry Pi data collection and processing | Standard-library collector for a driver’s CSV output or demo replay | Install on the Pi, connect the sensor driver, and verify timestamps, missing samples, and local recovery. |
| Edge ML and adaptive thresholds | Calibrated threshold demonstration and a portable C export of the Ridge moisture predictor | Select the target, measure inference there, and validate the predictor and thresholds with field data. |
| Maintain a suitable moisture range | Advisory shows an estimated target band, current moisture, and post-irrigation response | Confirm the band with an agronomist and measure how often actual root-zone moisture stays in range. |
| Timing, delay, and water requirement | Advisory workflow verified with demo weather and irrigation history | Compare suggested timing and volumes with agronomist advice during the pilot. |
| Crop quality and water use | Activity history and CSV export for evaluation | Compare metered water use, fruit quality, and days within the target band against a documented baseline. |

## Replay on a laptop or Raspberry Pi

The collector runs with Python 3.11 and the standard library. It accepts
timestamp, moisture at 15 cm and 30 cm as volumetric fractions, soil and
air temperatures in °C, and relative humidity in percent. It validates
values and ordering and writes newline-delimited JSON.

```sh
python3 edge/collect.py edge/demo-readings.csv --replay-demo
```

For a physical-sensor bench test, replace the demo CSV with the chosen driver's
calibrated CSV output and omit `--replay-demo` to preserve device timestamps.
Input is marked unverified and kept local. The optional upload accepts demo
replay only. Set `IRRIGATION_TOKEN` to an existing authorized demo session's
bearer token, then pass `--api` and `--field` for the target demo orchard.
Use a separate demo orchard for replay, with its timed simulator stopped.

## Export edge inference

```sh
source .venv/bin/activate
PYTHONPATH=backend python ml/train.py
PYTHONPATH=backend python ml/export_edge.py
```

The resulting `ml/artifacts/moisture_model.h` contains the model and its input
order. Include it in a C99-capable build. The test suite compares compiled C
predictions with Python predictions on the same held-out simulated samples.
The export contains no board driver and requires target-device validation.

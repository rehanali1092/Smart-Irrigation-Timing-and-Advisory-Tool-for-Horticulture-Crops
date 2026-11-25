# CODEX PROMPT: Smart Adaptive Irrigation Advisory System (Citrus) - Prototype

**Root folder name:** `smart-irrigation-advisor`

> How to use: create the folder, open it in Codex, save this whole file as `AGENTS.md` in the folder root, then paste the "PROMPT" section below as your first message.

---

## PROMPT

You are a senior full-stack and ML engineer. Build a working **prototype** in the folder `smart-irrigation-advisor`. Read all context below first, then give me a short plan, then build step by step, running tests and the app as you go.

### 1. Project context

- **Type:** Final Year Project (BS Computer Science, Namal University Mianwali).
- **Industry partner:** VAN-VGreen. Original brief title: "Smart Irrigation Timing Tool for Horticulture Crops". Our concept title: "Smart Adaptive Irrigation Advisory System for Citrus Crops".
- **Crop focus:** citrus (kinnow type orchards). Pomegranate (anar) may be added later, so keep crop data config-driven.
- **Problem:** farmers irrigate by habit or fixed schedules, which wastes water and money, harms fruit quality, and causes waterlogging or stress. Flood irrigation is the most common method in Pakistan.
- **Goal:** an advisory tool that tells the farmer whether to irrigate now or wait, when the next irrigation is due, and how much water (mm, litres, tube-well run time per acre), with a clear reason.
- **Advisory only.** The system must NOT control any pump or equipment.
- **Out of scope:** nutrients, crop rotation, computer vision, disease prediction, automatic pump control, SMS or WhatsApp messaging (notifications are shown inside the web app only).
- **Situation:** we visit the company tomorrow and will show a prototype. Real sensors are NOT installed yet. The prototype must use **simulated sensor data** and clearly label it "DEMO DATA" everywhere it appears. Never present simulated data as real.

### 1b. IMPORTANT: this is a working PROTOTYPE, not the production application

- Build a **working prototype that shows how the final application will work**. It is a demonstration for the company visit, not a deployable product.
- All sensor and field data is **simulated**. Weather uses fixtures with an optional live Open-Meteo call.
- It **must have a login system** (see section 2b). Users log in first and only then see the app.
- Prefer simple and reliable over complete. Cut anything that is not needed to demonstrate how the app works. Skip email verification, password reset and load handling.
- Show a permanent banner after login: "PROTOTYPE - SIMULATED DATA".
- Add a **Simulation Controls panel** (officer and demo users only) with **one-click scenarios** (section 5b) and manual controls (add rain, log an irrigation, inject a sensor fault, change soil preset, change orchard age, fast-forward one day). This is what makes the demo convincing. Each scenario must tell a short story on screen: what happened, and how the system reacted.

### 2. What the system does

Inputs: weather (temperature, humidity, wind, solar radiation or sunshine, rainfall, rain forecast), ET0, crop and orchard age, soil type, irrigation method, root-zone soil moisture (simulated now, real sensor later), irrigation history.

Outputs per field:
1. Irrigate now / Wait (and "Wait: rain expected" when delayed)
2. Expected days to next irrigation
3. Estimated water requirement in mm, litres per acre, and tube-well running time (given pump discharge)
4. Predicted soil moisture for the next days
5. Adaptive moisture threshold (learned for that field)
6. Short explanation ("why"), in English and Urdu
7. Alerts: heat stress, sensor fault, stale or missing data, possible clogged emitter, soil behaviour changed
8. In-app notifications written in simple language for the farmer (English and Urdu)
9. A downloadable CSV report per orchard

### 2b. Login and roles

- Login page with email and password. All other pages and API routes require a valid token.
- JWT access tokens, passwords hashed (bcrypt), secret from an environment variable. Logout button. Token expiry is fine at a few hours.
- Roles:
  - **farmer:** sees only their own fields and advisories.
  - **officer:** sees all fields in a multi-field dashboard (status colors: OK, irrigate soon, irrigate now, sensor issue), plus the Simulation Controls panel.
  - **admin:** manages users and can reset demo data.
- A `seed_demo.py` script creates demo accounts and data so the app is full on first login. Document the demo credentials in the README and mark them "demo only":
  - `farmer@demo.pk` / `Demo@1234`
  - `officer@demo.pk` / `Demo@1234`
  - `admin@demo.pk` / `Demo@1234`
- Seed 4 to 6 simulated fields (different soil types, orchard ages, irrigation methods) with about 30 days of simulated history, owned by different demo farmers.
- Keep registration simple (admin creates users, or a basic sign-up form). No email flows.

### 3. Core logic (FAO-56 water balance)

Keep every number in config files (`backend/app/config/*.json`), not hardcoded. Values below are **placeholders** to be verified with a VGreen agronomist; mark them so in the config with a `"verify": true` field.

- ETc = ET0 x Kc
- Total available water: TAW = 1000 x (theta_FC - theta_WP) x root_depth_m (mm)
- Readily available water: RAW = p x TAW (p default 0.5 for citrus)
- Daily depletion: Dr(t) = Dr(t-1) + ETc - rain_effective - irrigation_net (clamp between 0 and TAW)
- Trigger: irrigate when Dr >= RAW (or measured moisture falls below the adaptive threshold)
- Water to apply (net) = Dr, gross = Dr / application_efficiency
- Efficiency defaults: flood 0.60, sprinkler 0.75, drip 0.90
- Volume: 1 mm over 1 acre = 4046.86 litres. Pump time = volume / discharge (L/s)
- Days to next irrigation = (RAW - Dr) / forecast ETc, using the multi-day forecast
- Rain delay: if forecast effective rain over the next 48 hours is above a configurable amount, say "Wait".
- **Stress prevention rule:** a rain forecast may delay irrigation **only once per irrigation cycle**, and **never into crop stress**. Track a delay counter per cycle. If the delay was already used, or the depletion or measured moisture has reached the stress limit (configurable, for example depletion above a set fraction beyond RAW, or moisture near the wilting side), the advisory must change to "Irrigate now" even if rain is still forecast. If the forecast rain did not arrive, say so in the reason.
- Heat stress rule: if forecast Tmax exceeds a configurable limit, lower the trigger level (irrigate earlier) and raise a heat alert
- Orchard age factor: canopy cover and Kc depend on tree age (young, medium, mature). Use a placeholder table, e.g. young 20%, medium 50%, mature 70% canopy, mapped to Kc from the FAO-56 citrus table. Keep it editable.
- Soil library (placeholder volumetric FC/WP): sand 0.12/0.045, sandy loam 0.15/0.065, loam 0.25/0.12, clay loam 0.335/0.205, clay 0.36/0.22
- Default root depth 0.6 m (configurable)
- Irrigation method affects efficiency and wording. Flood: "notify the farmer" style advice. Drip and sprinkler: still advice only, with shorter and more frequent suggestions.

### 4. Adaptive part (edge ML)

Goal: the system learns each field's drying behaviour from sensor data and adjusts its decision threshold. Be honest: this is lightweight ML, small data.

- **Baseline:** pure FAO-56 model with textbook soil values.
- **Level 2:** calibrated model (fit field capacity, wilting point and drying rate from data with least squares, using scipy).
- **Level 3:** scikit-learn model (Ridge or small Random Forest) that predicts next-day soil moisture from soil moisture, soil temperature, air temperature, humidity, ET0, rain forecast and last irrigation.
- Output: predicted soil moisture and an adaptive threshold.
- Use time-based train/test split only, never a random split.
- Write `ml/evaluate.py` that compares baseline vs calibrated vs ML on held-out data and prints RMSE and a plot.
- Save the model with joblib. Keep it small enough to run on a Raspberry Pi.
- Do not claim online retraining. Retraining is a manual script.
- Call it "edge ML" or "lightweight ML" in the UI and docs. Do not use the word "TinyML" unless a model is really converted for a microcontroller.

### 4b. Adaptive calibration moment (key demo feature)

Show that the system **notices when the soil behaves differently from what it expected and tells the user**:
- Monitor the residual between the predicted and measured soil moisture. If it stays above a configurable limit for a configurable number of readings or days, flag a "soil behaviour changed" event.
- Re-estimate the drying rate and field-capacity parameters (calibration step) and update the adaptive threshold.
- Create an in-app notification, for example: "Soil is drying faster than before. Your irrigation trigger was updated from 24% to 27%."
- Show a **before and after** chart on the Moisture screen (old threshold vs new threshold, prediction error before vs after).
- The scenario "Soil changes" in the simulator switches the soil preset or drying rate mid-run to trigger this moment.

### 5. Simulator (replaces real sensors for now)

Create `simulator/` that generates realistic sensor data every N minutes:
- soil moisture at 15 cm and 30 cm, soil temperature, air temperature, humidity
- drying that follows the water balance, jumps after irrigation or rain events, sensor noise
- optional faults: stuck value, spikes, dropout
- 3 soil presets (sandy, loam, clay) so the demo can show different calibrated results
- writes readings straight to the database (default for the prototype), and can run as a background loop or be advanced manually by the Simulation Controls panel

Add a data-quality module: range checks, spike filter, stale-data check, and fallback to the model when the sensor is bad.

### 5b. One-click scenarios (Simulation Controls)

Each scenario is one button. It sets the simulator and weather fixture state, runs the advisory, and shows a story card with "What happened" and "How the system reacted".
1. **Hot dry day:** high ET0, no rain. Expect shorter days to next irrigation and a clear "Irrigate" advice.
2. **Rain forecast:** rain expected within 48 hours. Expect "Wait: rain expected" (delay used once).
3. **Rain did not come:** forecast rain fails and the soil keeps drying. Expect the system to correct itself, show "rain did not arrive", and avoid further delay (stress prevention).
4. **Heat wave:** Tmax above the heat limit. Expect a heat-stress alert and an earlier trigger.
5. **Clogged emitter (drip):** irrigation is logged but the moisture rise is much lower than expected. Expect an alert "irrigation had little effect, check emitters or pump" and a lower irrigation quality note.
6. **Soil changes:** triggers the adaptive calibration moment (section 4b).
Also add a **Reset scenario** button.

### 6. Weather

- Use the Open-Meteo API (hourly and daily forecast, including ET0 and rain), cached.
- Demo mode loads fixed JSON fixtures so the demo works with no internet.
- Default location: Sargodha (32.0836, 72.6711), editable per field.
- If the API fails, use the last cached data and show a "stale data" warning.

### 7. Tech stack

- Backend: Python 3.11, FastAPI, SQLAlchemy, SQLite for the demo (PostgreSQL ready through env variable), pydantic, pytest
- Auth: `pyjwt`, `passlib[bcrypt]`, FastAPI security utilities
- Messaging: not needed for the prototype. The simulator writes directly to the database. Keep an MQTT adapter as an optional extra only if time allows
- Frontend: React with Vite, Tailwind, Recharts. Mobile-friendly. English and Urdu toggle (RTL for Urdu)
- ML: numpy, pandas, scipy, scikit-learn, joblib
- DevOps (nice to have, only after the app works): Dockerfile, `docker-compose.yml`, a simple GitHub Actions workflow running tests. If time is short, plain `uvicorn` and `npm run dev` are enough
- Edge target: Raspberry Pi (keep dependencies light, document how to run on Pi)

### 8. Folder structure

```
smart-irrigation-advisor/
  AGENTS.md
  README.md
  docker-compose.yml
  .github/workflows/ci.yml
  backend/
    app/
      main.py
      api/            (routes: auth, users, fields, advisory, sensors, weather, history, simulation)
      core/           (water_balance.py, advisory.py, kc.py, soil.py, units.py)
      ml/             (calibration.py, predictor.py, threshold.py)
      services/       (auth.py, weather.py, quality.py, simulator_service.py, scenarios.py, notifications.py, report.py, i18n.py)
      models/         (db models, schemas)
      config/         (crops.json, soils.json, methods.json, thresholds.json)
    seed_demo.py
    tests/
    requirements.txt
  simulator/
    simulate.py
    presets.json
  ml/
    train.py
    evaluate.py
    notebooks/
  frontend/
    src/ (pages: Login, Advisory, Field Setup, Moisture Chart, Weather, History, Officer Dashboard, Simulation Controls)
  docs/
    architecture.md
    demo-script.md
    assumptions.md
  data/
    fixtures/         (sample weather JSON, sample sensor CSV)
```

### 9. API (minimum)

- `POST /auth/login`, `GET /auth/me` (token required for everything below, role checks on each route)
- `POST /simulation/event` (officer or admin): rain, irrigation, sensor fault, soil preset change, orchard age change, advance one day
- `POST /admin/reset-demo` (admin): reseed demo data
- `GET /notifications`, `POST /notifications/{id}/read` (in-app notifications for the logged-in user)
- `GET /fields/{id}/report.csv?from=&to=` download the orchard report (readings, advisories, irrigation logs, notifications)
- `POST /fields` create a field (name, crop, orchard_age, soil_type, irrigation_method, area_acres, pump_discharge_lps, lat, lon)
- `GET /fields` and `GET /fields/{id}`
- `POST /sensors/readings` ingest a reading
- `GET /fields/{id}/advisory` returns decision, days_to_next, water_mm, litres_per_acre, pump_minutes, predicted_moisture, threshold, reason_en, reason_ur, alerts, data_source ("demo" or "live")
- `GET /fields/{id}/history`
- `POST /fields/{id}/irrigation` log an irrigation event
- `GET /health`

### 10. Frontend screens

0. **Login page** (and logout), then role-based landing: farmers go to their advisory, officers to the Officer Dashboard.
0b. **Officer Dashboard:** table or cards of all fields with status colors, last reading time, and alerts.
1. **Advisory:** one big card "Irrigate now" or "Wait", days to next irrigation, litres per acre, pump time, reason, alerts, and a visible **DEMO DATA** badge.
2. **Moisture chart:** soil moisture (15 and 30 cm), threshold lines (FC, trigger, wilting), irrigation and rain markers, forecast.
3. **Weather:** ET0, rain forecast, temperature for the next days.
4. **Field setup:** a simple form (crop, age, soil, method, area, pump discharge).
5. **History:** past advisories and irrigation logs.
6. **Compare (for the demo):** baseline vs calibrated vs ML prediction against simulated "true" moisture.
7. **Simulation Controls** (officer and admin): one-click scenario buttons (section 5b) with story cards, plus manual controls for rain, irrigation, sensor fault, soil preset, orchard age, next day.
8. **Notification center:** bell icon with unread count, list of farmer-friendly messages in English and Urdu, mark as read. In-app only, no SMS or WhatsApp.
9. **Report export:** a "Download CSV report" button on each orchard page with a date range.

### 11. Rules for you (Codex)

- Do not invent data and present it as real. Label all simulated data.
- Keep logic in small, pure, tested functions. Write unit tests for the water balance, advice rules, unit conversions and rain delay.
- Handle exceptions: missing weather, sensor out of range, stale data, unknown crop or soil. Return a safe advisory plus a clear alert, never a crash.
- Keep numbers in config and mark unverified ones.
- Add `docs/assumptions.md` listing every placeholder value that needs agronomist confirmation.
- Keep code readable with short comments. Avoid over-engineering.
- No pump control code anywhere.
- Prototype shortcuts are allowed (SQLite, seeded demo users, simple UI), but passwords must be hashed and secrets must come from environment variables.
- The aim is a smooth, believable demo of how the app works. Keep the scope small and the features reliable.

### 12. Build order (do in this order, show me the result of each step)

1. Scaffold the folders, backend skeleton, config files and tests setup.
2. Water balance and advisory logic with unit tests.
3. Simulator and data-quality module.
4. Weather service with fixtures.
5. Database, auth (login, JWT, roles) and API, plus `seed_demo.py` with demo users and simulated fields.
6. Frontend: Login, role-based landing, Advisory, Moisture chart.
7. Officer Dashboard, Simulation Controls with the one-click scenarios, stress prevention rule, and the notification center.
8. Calibration and ML predictor with `ml/evaluate.py`, the adaptive calibration moment (before and after chart), the Compare screen, and CSV report export.
9. Urdu text, polish, README with run commands, then Docker and CI only if time remains.

### 13. Acceptance criteria for tomorrow's demo

- Two simple commands (backend and frontend) start everything, and `seed_demo.py` loads demo data.
- Login works with the demo accounts. Wrong password is rejected. A farmer cannot see another farmer's field. The officer sees all fields.
- Create a citrus field and see a correct advisory with litres per acre and pump time.
- Move to a different soil preset and see a different threshold and days to next irrigation.
- Simulate rain forecast and see "Wait: rain expected".
- Simulate a sensor fault and see the fallback alert.
- Compare chart shows baseline vs calibrated vs ML error numbers.
- The presenter can use the Simulation Controls panel to trigger the one-click scenarios (hot dry day, rain forecast, rain did not come, heat wave, clogged emitter, soil changes) and see the advisory change live with a story card.
- A rain forecast delays irrigation once, and the system never delays into stress.
- The "soil changes" scenario produces a notification and a before and after threshold chart.
- Notifications appear inside the app only, in simple language, in English and Urdu.
- "Download CSV report" works for an orchard and the file opens in Excel.
- Every simulated value is labelled DEMO DATA, and the PROTOTYPE banner shows on every page after login.

### 14. Roadmap to show the company (do not build now)

Real sensor node on Raspberry Pi, field data collection, gravimetric sensor calibration, real validation against farmer practice, orchard-age and variety learning, pomegranate support.

---

## QUESTIONS TO ASK THE COMPANY (not for Codex)

1. Orchard age groups and their typical canopy size and variety names.
2. Their Kc, root depth and allowed depletion values.
3. Irrigation method per area and typical tube-well discharge.
4. Rainfall records and area-wise classification they can share.
5. Whether they want age, variety and nutrients as part of the novelty or later work.
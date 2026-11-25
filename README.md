# Smart Irrigation Advisor

A citrus irrigation advisory prototype. Use Python 3.11 and Node 22.12 or newer.

### Run the demo from one terminal

From the repository root, run `npm run setup` once while you have internet
access. It installs Python and frontend dependencies and trains the demo
models. Before the visit, confirm the app starts on the laptop you will use.

```sh
npm run dev
```

Open the **Local** URL printed by Vite. The command seeds the demo database,
starts both services, and picks another port if a default port is occupied.
No virtual environment activation or manual secret is needed. Press Ctrl+C
to stop both services. Once setup is complete, demo mode can run offline.

### Manual development setup

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m pytest
PYTHONPATH=backend python ml/train.py
export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python backend/seed_demo.py
python -m uvicorn app.main:app --app-dir backend
```

The backend exposes `GET /health`. See [agronomist verification](docs/assumptions.md) for prototype settings.

From the repository root, generate one JSON reading labeled `DEMO DATA` with
`PYTHONPATH=backend python -m simulator.simulate --soil loam`. Add `--loop`
for periodic output. Manual simulation calls use `Simulator.advance()`.
The seed command stores 30 days of simulator output across four orchards in
`backend/irrigation.db`. Set `DATABASE_URL` to override the SQLite database.
For PostgreSQL, install `psycopg` and use a `postgresql+psycopg://` URL.

Demo-only accounts (all use `Demo@1234`):

| Email | Role |
| --- | --- |
| `farmer@demo.pk` | Farmer |
| `farmer2@demo.pk` | Second farmer |
| `officer@demo.pk` | Officer |
| `admin@demo.pk` | Admin |

`POST /auth/login` accepts a JSON email and password. Use the returned token
as `Authorization: Bearer <token>`. The admin can create accounts via
`POST /admin/users` and restore seeded orchards via `POST /admin/reset-demo`.
In the app, admins land in **System administration** to create accounts,
review the simulated data inventory and restore the four seeded orchards.
Officers land in **Orchard overview** to review alerts and run scenarios.
**Orchard setup** lets officers add or edit a demo orchard and assign it to a
farmer. Use **+ Add orchard** from the officer dashboard or the setup page.
After updating the application, stop any older running instance with Ctrl+C
and start it again with `npm run dev` so new API routes are available.
**Advisory → Record irrigation** logs applied volume or converts pump
runtime using the orchard's discharge. The advisory compares recommended and
recorded volume and shows the subsequent moisture change when usable readings
exist on both sides of the event.
Use **Activity log** to see timestamped samples, recommendations and water events.
Officers can start a timed simulation for a selected orchard. It advances the
simulated clock on each sample, writes records to the database and stops when
the workspace closes. Farmers can follow the log for their own orchards.
The Advisory and Soil moisture screens auto-refresh at the selected interval.
The **Weather** page shows the current demo forecast used for advice, including
scenario overrides. Select **Live weather (Open-Meteo)** for current conditions
and the local forecast when internet is available. **Preview with live weather**
recalculates advice using that forecast and the orchard's DEMO DATA, without
changing the offline advisory or irrigation history. See the
[field pilot checklist](docs/field-pilot.md) for edge tools and hardware validation.

**Settings** includes password change and a device-local refresh interval.
**Forgot password?** sends a recovery request to the demo admin for a farmer
or officer account. The admin verifies identity offline and sets a temporary
password. No email is sent. Password updates invalidate existing access tokens.

In a second terminal, start the frontend with Node 22.12 or newer:

```sh
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173` and sign in with a demo account. Vite forwards
API calls to FastAPI on port 8000. Run `npm run build` to check the frontend
build. Signing out clears the local session token.

See [the officer demo script](docs/demo-script.md) for the dashboard,
simulation scenarios and notification walkthrough.

The **Compare models** page uses a chronological holdout from simulated data.
The Ridge artifact is trained manually with `PYTHONPATH=backend python ml/train.py`.
Run `PYTHONPATH=backend python ml/evaluate.py` for RMSE and an SVG chart in
`ml/artifacts/`. Model results are for the simulation only.
Use **Download CSV report** on the Advisory screen to export the selected
orchard's records. Report dates are inclusive in Asia/Karachi.

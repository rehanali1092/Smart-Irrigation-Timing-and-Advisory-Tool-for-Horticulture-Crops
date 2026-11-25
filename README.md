# Smart Irrigation Advisor

A citrus irrigation advisory prototype. Use Python 3.11 for development.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m pytest
python -m uvicorn app.main:app --app-dir backend
```

The backend exposes `GET /health`. See [agronomist verification](docs/assumptions.md) for prototype settings.

From the repository root, generate one JSON reading labeled `DEMO DATA` with
`PYTHONPATH=backend python -m simulator.simulate --soil loam`. Add `--loop`
for periodic output. Manual simulation calls use `Simulator.advance()`.
Database persistence is scheduled for build step 5.

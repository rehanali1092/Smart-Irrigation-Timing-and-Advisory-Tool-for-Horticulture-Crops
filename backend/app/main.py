from fastapi import FastAPI

app = FastAPI(title="Smart Irrigation Advisor Prototype", docs_url=None,
              redoc_url=None, openapi_url=None)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.models.db import initialize_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_db()
    yield


app = FastAPI(title="Smart Irrigation Advisor Prototype", docs_url=None,
              redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

"""API FastAPI de scoring."""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from aml.config import load_params
from aml.serving.auth_routes import router as auth_router
from aml.serving.console import router as console_router
from aml.serving.model_store import ModelStore
from aml.serving.schemas import validate_feature_payload
from aml.serving.security import require_api_key

LOGGER = logging.getLogger(__name__)
STORE = ModelStore()


@asynccontextmanager
async def lifespan(app: FastAPI):
    STORE.load()
    yield


app = FastAPI(title="AML Intelligence", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
        "http://127.0.0.1:8080",
        "http://localhost:8080",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["X-API-Key", "Authorization", "Content-Type"],
    allow_credentials=True,
)
app.include_router(auth_router)
app.include_router(console_router)


@app.middleware("http")
async def add_process_time(request: Request, call_next):
    request_id = str(uuid.uuid4())
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Process-Time-ms"] = f"{elapsed_ms:.2f}"
    response.headers["X-Request-Id"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    LOGGER.debug(
        "request_id=%s method=%s status=%s duration_ms=%.2f",
        request_id,
        request.method,
        response.status_code,
        elapsed_ms,
    )
    return response


class ScoreRequest(BaseModel):
    tx_id: int | None = None
    features: dict[str, float | int | str | None] = Field(default_factory=dict)


class BatchRequest(BaseModel):
    items: list[ScoreRequest]


@app.get("/health")
def health():
    if not STORE.ready:
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ok", "model_version": STORE.info.get("model_version")}


@app.get("/v1/model-info")
def model_info(_: str = Depends(require_api_key)):
    if not STORE.ready:
        raise HTTPException(status_code=503, detail="Modèle introuvable.")
    return {
        "model_version": STORE.info.get("model_version"),
        "threshold": STORE.threshold,
        "git_commit": STORE.info.get("git_commit"),
        "data_hash": STORE.info.get("data_hash"),
    }


def _frame_from_request(payload: ScoreRequest) -> pd.DataFrame:
    if not STORE.ready:
        raise HTTPException(status_code=503, detail="Modèle introuvable.")
    try:
        row = validate_feature_payload(payload.features, STORE.schema)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.tx_id is not None:
        row["tx_id"] = payload.tx_id
    return pd.DataFrame([row])


@app.post("/v1/score")
def score(payload: ScoreRequest, _: str = Depends(require_api_key)):
    frame = _frame_from_request(payload)
    return STORE.score_frame(frame)[0]


@app.post("/v1/score/batch")
def score_batch(payload: BatchRequest, _: str = Depends(require_api_key)):
    limit = int(load_params()["serving"]["batch_limit"])
    if len(payload.items) > limit:
        raise HTTPException(status_code=422, detail=f"Lot limité à {limit} éléments.")
    frames = [_frame_from_request(item) for item in payload.items]
    frame = pd.concat(frames, ignore_index=True)
    return {"items": STORE.score_frame(frame)}


@app.get("/v1/transactions/{tx_id}/score")
def score_demo(tx_id: int, _: str = Depends(require_api_key)):
    if not STORE.ready or STORE.demo is None:
        raise HTTPException(status_code=503, detail="Jeu de démonstration introuvable.")
    match = STORE.demo.loc[STORE.demo["tx_id"] == tx_id]
    if match.empty:
        raise HTTPException(status_code=404, detail="Transaction de démonstration introuvable.")
    return STORE.score_frame(match)[0]

"""Shared GlucoPlan research API."""
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .glucose import router as glucose_router
from .weight import router as weight_router


def create_app(model_dir: Path | None = None):
    app = FastAPI(title="GlucoPlan research API", version="1.1")
    app.include_router(weight_router)
    app.include_router(glucose_router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_, error):
        # Do not echo health inputs; non-finite values also cannot be encoded
        # in a standards-compliant JSON error response.
        detail = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()]
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.get("/health")
    def health():
        return {"status": "ok", "scope": "GlucoPlan research API"}

    # Dockerfile.weight ships without screening/ and the ML packages; /risk is then not registered.
    try:
        from ..screening.risk import MODEL_DIR, RiskRequest, RiskService
    except ModuleNotFoundError:
        return app

    @lru_cache(maxsize=1)
    def service():
        return RiskService(model_dir if model_dir is not None else MODEL_DIR)

    @app.post("/risk")
    def risk(request: RiskRequest):
        try:
            model = service()
        except (OSError, ValueError, ImportError):
            raise HTTPException(503, "Frozen M1 models are unavailable or failed integrity checks")
        try:
            return model.predict(request)
        except (ValueError, OverflowError, ZeroDivisionError):
            raise HTTPException(422, "Inputs cannot be processed by the frozen screening contract")

    return app


app = create_app()

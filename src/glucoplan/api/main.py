"""GlucoPlan research API."""
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .glucose import router as glucose_router
from .weight import router as weight_router


def create_app():
    app = FastAPI(title="GlucoPlan research API")
    app.include_router(weight_router)
    app.include_router(glucose_router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_, error):
        # Omit submitted health data and non-JSON numbers from error responses.
        detail = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
                  for item in error.errors()]
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.get("/health")
    def health():
        return {"status": "ok", "scope": "GlucoPlan research API"}

    return app


app = create_app()

from fastapi import FastAPI

from furaha.modules.telecom.ussd.routes import router as ussd_router


def create_app() -> FastAPI:
    app = FastAPI(title="Furaha", version="0.1.0")
    app.include_router(ussd_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import ai as ai_router
from app.api.v1 import auth as auth_router
from app.api.v1 import connectors as connectors_router
from app.api.v1 import dashboard as dashboard_router
from app.api.v1 import factory as factory_router
from app.connectors import ConnectorRegistry, sync_scheduler
from app.core.config import get_settings
from app.core.constants import DataCompleteness

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    sync_scheduler.start()
    try:
        yield
    finally:
        sync_scheduler.shutdown()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(factory_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(connectors_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(dashboard_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(ai_router.router, prefix=settings.API_V1_PREFIX)


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "adapters": ConnectorRegistry.list_types(),
        "data_completeness": DataCompleteness.PARTIAL.value,
    }

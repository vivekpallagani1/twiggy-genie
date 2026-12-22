import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.addresses import router as addresses_router
from app.api.auth import router as auth_router
from app.api.cart import router as cart_router
from app.api.eval import router as eval_router
from app.api.genie import router as genie_router
from app.api.health import router as health_router
from app.api.orders import router as orders_router
from app.api.profile import router as profile_router
from app.api.restaurants import router as restaurants_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import get_session_factory
from app.mcp_server.server import create_mcp_asgi_app, mcp
from app.services.simulator_service import advance_all_active_orders

logger = logging.getLogger(__name__)


async def _order_lifecycle_worker(stop_event: asyncio.Event) -> None:
    """Periodic restart-safe worker advancing active simulated orders in short-lived sessions."""
    settings = get_settings()
    session_factory = get_session_factory()
    while not stop_event.is_set():
        try:
            with session_factory() as db:
                advance_all_active_orders(db, settings=settings)
                db.commit()
        except Exception:
            logger.exception("Order lifecycle background tick failed")
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=settings.order_lifecycle_poll_seconds
            )
        except TimeoutError:
            continue


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Starting %s in %s mode", settings.app_name, settings.environment)
    stop_event = asyncio.Event()
    worker_task = asyncio.create_task(_order_lifecycle_worker(stop_event))
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        stop_event.set()
        worker_task.cancel()
        try:
            await worker_task
        except asyncio.CancelledError:
            pass
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Twiggy Genie modular monolith API (Phase 1 foundation).",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(profile_router)
    app.include_router(addresses_router)
    app.include_router(eval_router)
    app.include_router(restaurants_router)
    app.include_router(cart_router)
    app.include_router(orders_router)
    app.include_router(genie_router)
    # Mount authenticated Streamable HTTP MCP server directly so /mcp has no redirect.
    app.mount("/", create_mcp_asgi_app())
    return app


app = create_app()

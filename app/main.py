"""FastAPI application entrypoint for AWS Video Stream."""

from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from app.api.routes import analytics, playback, subtitles, videos
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.database.connection import init_db

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    init_db()
    logger.info("AWS Video Stream backend initialized.")
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="AWS-native video streaming platform (MediaConvert + Transcribe + S3 + CloudFront)",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(videos.router, prefix=settings.api_v1_prefix)
    app.include_router(playback.router, prefix=settings.api_v1_prefix)
    app.include_router(subtitles.router, prefix=settings.api_v1_prefix)
    app.include_router(analytics.router, prefix=settings.api_v1_prefix)

    @app.get("/health", tags=["health"])
    def health_check():
        return {"status": "ok", "aws_mock_mode": settings.aws_mock_mode}

    return app


app = create_app()

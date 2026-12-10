"""Structured logging configuration for AWS Video Stream."""

import logging
import sys
from typing import Any


def configure_logging(level: int = logging.INFO) -> None:
    """Configure root logger with consistent timestamped formatting."""
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    if not root_logger.handlers:
        root_logger.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Get a module-scoped logger."""
    return logging.getLogger(name)


def log_event(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    """Emit a structured key=value log message."""
    extras = " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)
    msg = f"event={event}" if not extras else f"event={event} {extras}"
    logger.log(level, msg)

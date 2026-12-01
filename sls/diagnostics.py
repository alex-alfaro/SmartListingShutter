"""Persistent server diagnostics and per-operation correlation."""

from contextvars import ContextVar
from functools import wraps
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import time
from uuid import uuid4


request_id = ContextVar("diagnostic_request_id", default="-")
logger = logging.getLogger("sls")


class RequestFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id.get()
        return True


def configure_logging(root):
    """Configure once per server process, before accepting requests."""
    if logger.handlers:
        return
    directory = Path(root) / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    # Separate files keep rotation safe when multiple app instances run.
    path = directory / f"server-{os.getpid()}.log"
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s pid=%(process)d request=%(request_id)s %(message)s")
    for handler in (RotatingFileHandler(path, maxBytes=5_000_000, backupCount=3,
                                       encoding="utf-8"), logging.StreamHandler()):
        handler.setFormatter(formatter)
        handler.addFilter(RequestFilter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.info("Server diagnostics enabled file=%s", path)


def diagnose(operation):
    """Log callback boundaries without serializing arguments or results."""
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            token = request_id.set(uuid4().hex)
            started = time.monotonic()
            logger.info("%s started", operation)
            try:
                result = function(*args, **kwargs)
            except Exception:
                logger.exception("%s failed elapsed=%.3fs", operation, time.monotonic() - started)
                raise
            else:
                logger.info("%s completed elapsed=%.3fs", operation, time.monotonic() - started)
                return result
            finally:
                request_id.reset(token)
        return wrapped
    return decorate

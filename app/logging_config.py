"""Structured logging setup.

Design goal: it must be impossible for a normal request/response cycle to
leak secrets, tokens, emails, storage keys, signed URLs, provider URLs or
raw provider payloads into logs, because none of those ever get logged in
the first place -- log records only ever contain ids, statuses and action
names that this service itself defines.

Free-text fields the client supplies (title, description, approve comment,
reject/cancel reason) are treated as user content, not secrets, but are
still kept out of INFO-level logs to minimize blast radius; only their
presence/length is logged, never their value.
"""
import logging
import sys

from pythonjsonlogger import jsonlogger

from app.config import get_settings


def configure_logging() -> None:
    settings = get_settings()
    handler = logging.StreamHandler(sys.stdout)
    formatter = jsonlogger.JsonFormatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s", rename_fields={"asctime": "timestamp", "levelname": "level"}
    )
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level)

    # Uvicorn's access logger already avoids logging headers/bodies by
    # default; keep it, but route through the same JSON handler.
    for noisy in ("uvicorn.access", "uvicorn.error"):
        logging.getLogger(noisy).handlers = [handler]


audit_logger = logging.getLogger("approval_service.audit")

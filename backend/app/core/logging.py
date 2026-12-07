"""Structured logging with secret redaction."""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

from app.core.security import redact


class RedactingJsonFormatter(logging.Formatter):
    def __init__(self, as_json: bool = True) -> None:
        super().__init__()
        self.as_json = as_json

    def format(self, record: logging.LogRecord) -> str:
        message = redact(record.getMessage())
        extra = {
            k: v
            for k, v in record.__dict__.items()
            if k.startswith("ctx_")
        }
        if record.exc_info:
            extra["exc"] = redact(self.formatException(record.exc_info))
        if not self.as_json:
            ctx = " ".join(f"{k[4:]}={v}" for k, v in extra.items() if k != "exc")
            base = f"{datetime.now().isoformat(timespec='seconds')} {record.levelname:<7} {record.name}: {message} {ctx}"
            return base + ("\n" + extra["exc"] if "exc" in extra else "")
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": message,
            **{k[4:] if k.startswith("ctx_") else k: redact(str(v)) for k, v in extra.items()},
        }
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", as_json: bool = True) -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    for h in list(root.handlers):
        root.removeHandler(h)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(RedactingJsonFormatter(as_json))
    root.addHandler(handler)
    # httpx logs full URLs at INFO; keep it quiet.
    logging.getLogger("httpx").setLevel(logging.WARNING)


def ctx(**kwargs: object) -> dict[str, dict[str, object]]:
    """Helper: logger.info("msg", extra=ctx(project_id=...))."""
    return {"extra": {f"ctx_{k}": v for k, v in kwargs.items()}}

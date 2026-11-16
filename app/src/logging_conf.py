"""Structured JSON logging: one JSON object per line on stdout (Handout §B6)."""

import json
import logging
import sys
from datetime import UTC, datetime

# Fields copied from a LogRecord's `extra` into the JSON line when present.
REQUEST_FIELDS = ("method", "path", "status", "latency_ms", "request_id")


class JsonFormatter(logging.Formatter):
    def __init__(self, version: str) -> None:
        super().__init__()
        self.version = version

    def format(self, record: logging.LogRecord) -> str:
        line = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "msg": record.getMessage(),
            "version": self.version,
        }
        for field in REQUEST_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                line[field] = value
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, separators=(",", ":"))


def configure_logging(version: str) -> logging.Logger:
    logger = logging.getLogger("zt-app")
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(version))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = True  # lets pytest's caplog observe records
    return logger

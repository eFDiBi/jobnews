"""configure_logging; JSON or human-readable handlers based on --mode."""

import logging
from logging.handlers import RotatingFileHandler
from pythonjsonlogger.json import JsonFormatter

from jobnews.security import SecretRedactingFilter

_QUIET_LOGGERS = ("httpx", "httpcore", "telegram")


def configure_logging(mode: str, file_logging: bool = True) -> None:
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
        h.close()
    root.setLevel(logging.INFO)
    # Request URLs of these libraries contain the Telegram bot token.
    for noisy in _QUIET_LOGGERS:
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if mode in ("once", "daemon"):
        formatter = JsonFormatter(
            fmt="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
    else:
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(SecretRedactingFilter())
    root.addHandler(stream_handler)

    if not file_logging:
        return
    file_handler = RotatingFileHandler(
        "daemon.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=3,
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(SecretRedactingFilter())
    root.addHandler(file_handler)

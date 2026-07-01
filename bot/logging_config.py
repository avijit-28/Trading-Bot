"""Centralized logging setup for the trading bot.

Two handlers are configured:
- A rotating file handler that captures DEBUG and above (every request,
  response, and error) into logs/trading_bot.log — this is the audit trail
  required for the deliverables.
- A console handler that only shows INFO and above so normal usage isn't
  drowned in noise.
"""

import logging
import os
from logging.handlers import RotatingFileHandler

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
LOG_FILE = os.path.join(LOG_DIR, "trading_bot.log")

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(log_level: str = "DEBUG") -> logging.Logger:
    """Configure and return the root logger for the bot.

    Safe to call multiple times (e.g. in tests) — handlers are not
    duplicated.
    """
    os.makedirs(LOG_DIR, exist_ok=True)

    logger = logging.getLogger("trading_bot")
    logger.setLevel(logging.DEBUG)

    if logger.handlers:
        # Already configured (e.g. re-entrant call) — avoid duplicate lines.
        return logger

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.propagate = False

    return logger


def get_logger(name: str) -> logging.Logger:
    """Get a module-level child logger under the 'trading_bot' namespace."""
    return logging.getLogger(f"trading_bot.{name}")

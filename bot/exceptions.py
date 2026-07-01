"""Custom exceptions used across the trading bot."""


class TradingBotError(Exception):
    """Base class for all trading bot errors."""


class ValidationError(TradingBotError):
    """Raised when user-supplied input fails validation."""


class APIError(TradingBotError):
    """Raised when Binance returns an error response (4xx/5xx with a Binance
    error code and message)."""

    def __init__(self, message: str, code: int | None = None, status_code: int | None = None):
        super().__init__(message)
        self.code = code
        self.status_code = status_code

    def __str__(self) -> str:
        parts = [super().__str__()]
        if self.code is not None:
            parts.append(f"binance_code={self.code}")
        if self.status_code is not None:
            parts.append(f"http_status={self.status_code}")
        return " | ".join(parts)


class NetworkError(TradingBotError):
    """Raised when a request could not reach Binance at all (timeout, DNS,
    connection refused, etc.)."""

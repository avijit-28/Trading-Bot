"""Thin REST client for Binance USDT-M Futures (Testnet by default).

Implemented with plain `requests` + manual HMAC-SHA256 signing instead of
the `python-binance` package so the exact request being sent/logged is
transparent and there is no dependency on a third-party wrapper staying
in sync with Binance's API. Swapping this for `python-binance` later is
a drop-in change since callers only see `place_order()` / `get_server_time()`.
"""

import hashlib
import hmac
import time
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import requests

from .exceptions import APIError, NetworkError
from .logging_config import get_logger

logger = get_logger("client")

TESTNET_BASE_URL = "https://testnet.binancefuture.com"
MAINNET_BASE_URL = "https://fapi.binance.com"

DEFAULT_TIMEOUT = 10  # seconds


class BinanceFuturesClient:
    """Minimal signed REST client for the Binance USDT-M Futures API."""

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        testnet: bool = True,
        base_url: Optional[str] = None,
        timeout: int = DEFAULT_TIMEOUT,
    ):
        if not api_key or not api_secret:
            raise ValueError("api_key and api_secret are required.")

        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = base_url or (TESTNET_BASE_URL if testnet else MAINNET_BASE_URL)
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"X-MBX-APIKEY": self.api_key})

    # ------------------------------------------------------------------ #
    # Low-level request plumbing
    # ------------------------------------------------------------------ #
    def _sign(self, params: Dict[str, Any]) -> Dict[str, Any]:
        params = dict(params)
        params["timestamp"] = int(time.time() * 1000)
        params.setdefault("recvWindow", 5000)
        query_string = urlencode(params, doseq=True)
        signature = hmac.new(
            self.api_secret.encode("utf-8"), query_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        params["signature"] = signature
        return params

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        signed: bool = False,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        params = params or {}

        if signed:
            params = self._sign(params)

        redacted = {k: v for k, v in params.items() if k != "signature"}
        logger.debug("REQUEST %s %s params=%s", method, url, redacted)

        try:
            response = self.session.request(
                method, url, params=params if method == "GET" else None,
                data=params if method != "GET" else None,
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            logger.error("NETWORK ERROR calling %s %s: %s", method, url, exc)
            raise NetworkError(f"Could not reach Binance ({method} {path}): {exc}") from exc

        logger.debug("RESPONSE status=%s body=%s", response.status_code, response.text)

        try:
            payload = response.json()
        except ValueError:
            payload = {"raw": response.text}

        if not response.ok:
            code = payload.get("code") if isinstance(payload, dict) else None
            msg = payload.get("msg") if isinstance(payload, dict) else str(payload)
            logger.error(
                "API ERROR status=%s code=%s msg=%s", response.status_code, code, msg
            )
            raise APIError(msg or "Unknown Binance API error", code=code, status_code=response.status_code)

        return payload

    # ------------------------------------------------------------------ #
    # Public endpoints
    # ------------------------------------------------------------------ #
    def ping(self) -> Dict[str, Any]:
        return self._request("GET", "/fapi/v1/ping")

    def get_server_time(self) -> Dict[str, Any]:
        return self._request("GET", "/fapi/v1/time")

    def get_symbol_price(self, symbol: str) -> Dict[str, Any]:
        return self._request("GET", "/fapi/v1/ticker/price", {"symbol": symbol})

    # ------------------------------------------------------------------ #
    # Signed (account) endpoints
    # ------------------------------------------------------------------ #
    def get_account(self) -> Dict[str, Any]:
        return self._request("GET", "/fapi/v2/account", signed=True)

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
        time_in_force: str = "GTC",
    ) -> Dict[str, Any]:
        """Place a new order on /fapi/v1/order.

        MARKET orders omit price/timeInForce. LIMIT orders require both.
        STOP / STOP_MARKET orders require stopPrice (STOP also needs price).
        """
        params: Dict[str, Any] = {
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "quantity": quantity,
        }

        if order_type == "LIMIT":
            params["price"] = price
            params["timeInForce"] = time_in_force
        elif order_type == "STOP":
            params["price"] = price
            params["stopPrice"] = stop_price
            params["timeInForce"] = time_in_force
        elif order_type == "STOP_MARKET":
            params["stopPrice"] = stop_price

        return self._request("POST", "/fapi/v1/order", params, signed=True)

    def get_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        return self._request(
            "GET", "/fapi/v1/order", {"symbol": symbol, "orderId": order_id}, signed=True
        )

    def cancel_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        return self._request(
            "DELETE", "/fapi/v1/order", {"symbol": symbol, "orderId": order_id}, signed=True
        )

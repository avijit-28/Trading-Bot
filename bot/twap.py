"""TWAP (Time-Weighted Average Price) strategy order.

A TWAP order isn't a native Binance order type — it's a client-side
execution strategy: split a large quantity into N equal-sized MARKET
child orders and space them evenly across a time window. This reduces
market impact versus firing the whole size at once.

This module reuses the exact same validated `place_order()` pipeline
(bot.orders) for every child order, so every slice gets the same
request/response logging, and the same ValidationError / APIError /
NetworkError handling as a normal single order.
"""

import time
from typing import Any, Dict, List, Optional

from .client import BinanceFuturesClient
from .exceptions import APIError, NetworkError
from .logging_config import get_logger
from .orders import place_order
from .validators import validate_twap_params

logger = get_logger("twap")


def run_twap(
    client: BinanceFuturesClient,
    symbol: str,
    side: str,
    total_quantity,
    duration_seconds,
    num_slices,
    on_slice=None,
) -> Dict[str, Any]:
    """Execute a TWAP order: `num_slices` equal MARKET child orders spread
    evenly across `duration_seconds`.

    `on_slice(index, total, response_or_none, error_or_none)` is an
    optional callback fired after each slice, useful for CLI progress
    output without coupling this module to any particular UI.

    Returns a summary dict with per-slice results and totals. Does not
    raise on individual slice failures (a slow market shouldn't abort
    the whole strategy) — failures are recorded per-slice, and the
    overall run only raises if every single slice fails.
    """
    duration, slices = validate_twap_params(duration_seconds, num_slices)
    total_qty = float(total_quantity)
    if total_qty <= 0:
        raise ValueError("total_quantity must be greater than 0.")

    slice_qty = round(total_qty / slices, 8)
    interval = duration / slices if slices > 1 else 0

    logger.info(
        "Starting TWAP: symbol=%s side=%s total_qty=%s slices=%s slice_qty=%s duration=%ss interval=%.2fs",
        symbol, side, total_qty, slices, slice_qty, duration, interval,
    )

    results: List[Dict[str, Any]] = []
    filled_qty = 0.0
    errors = 0

    for i in range(1, slices + 1):
        logger.info("TWAP slice %d/%d: placing MARKET order for %s %s", i, slices, slice_qty, symbol)
        try:
            response = place_order(
                client=client,
                symbol=symbol,
                side=side,
                order_type="MARKET",
                quantity=slice_qty,
            )
            results.append({"slice": i, "status": "ok", "response": response})
            filled_qty += slice_qty
            if on_slice:
                on_slice(i, slices, response, None)
        except (APIError, NetworkError) as exc:
            logger.error("TWAP slice %d/%d FAILED: %s", i, slices, exc)
            results.append({"slice": i, "status": "error", "error": str(exc)})
            errors += 1
            if on_slice:
                on_slice(i, slices, None, exc)

        # Don't sleep after the final slice.
        if i < slices and interval > 0:
            time.sleep(interval)

    summary = {
        "symbol": symbol,
        "side": side,
        "requested_quantity": total_qty,
        "filled_quantity": round(filled_qty, 8),
        "slices_total": slices,
        "slices_ok": slices - errors,
        "slices_failed": errors,
        "results": results,
    }

    logger.info(
        "TWAP complete: %s/%s slices succeeded, filled_quantity=%s/%s",
        summary["slices_ok"], slices, summary["filled_quantity"], total_qty,
    )

    if errors == slices:
        raise APIError(f"All {slices} TWAP slices failed — see log for per-slice errors.")

    return summary

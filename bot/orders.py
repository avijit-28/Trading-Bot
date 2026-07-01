"""Order placement logic — sits between the CLI and the raw API client.

Responsible for: validating input, logging the outgoing request summary,
calling the client, and formatting the response for both the logger and
the console.
"""

from typing import Any, Dict, Optional

from .client import BinanceFuturesClient
from .exceptions import APIError, NetworkError, ValidationError
from .logging_config import get_logger
from .validators import validate_order_input

logger = get_logger("orders")


def build_order_summary(order: Dict[str, Any]) -> str:
    lines = [
        "Order Request Summary",
        f"  Symbol      : {order['symbol']}",
        f"  Side        : {order['side']}",
        f"  Type        : {order['type']}",
        f"  Quantity    : {order['quantity']}",
    ]
    if order.get("price") is not None:
        lines.append(f"  Price       : {order['price']}")
    if order.get("stop_price") is not None:
        lines.append(f"  Stop Price  : {order['stop_price']}")
    return "\n".join(lines)


def build_response_summary(response: Dict[str, Any]) -> str:
    lines = [
        "Order Response",
        f"  Order ID    : {response.get('orderId')}",
        f"  Status      : {response.get('status')}",
        f"  Symbol      : {response.get('symbol')}",
        f"  Side        : {response.get('side')}",
        f"  Type        : {response.get('type')}",
        f"  Executed Qty: {response.get('executedQty')}",
    ]
    avg_price = response.get("avgPrice")
    if avg_price is not None:
        lines.append(f"  Avg Price   : {avg_price}")
    if response.get("price") not in (None, "0", 0, "0.00000000"):
        lines.append(f"  Order Price : {response.get('price')}")
    return "\n".join(lines)


def place_order(
    client: BinanceFuturesClient,
    symbol: str,
    side: str,
    order_type: str,
    quantity,
    price: Optional[float] = None,
    stop_price: Optional[float] = None,
) -> Dict[str, Any]:
    """Validate input, place the order, and return the raw Binance response.

    Raises ValidationError / APIError / NetworkError on failure — the CLI
    layer is responsible for catching these and presenting clean messages.
    """
    order = validate_order_input(
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=quantity,
        price=price,
        stop_price=stop_price,
    )

    summary = build_order_summary(order)
    print(summary)
    logger.info("Placing order: %s", {k: v for k, v in order.items() if v is not None})

    try:
        response = client.place_order(
            symbol=order["symbol"],
            side=order["side"],
            order_type=order["type"],
            quantity=order["quantity"],
            price=order["price"],
            stop_price=order["stop_price"],
        )
    except APIError as exc:
        logger.error("Order REJECTED by Binance: %s", exc)
        raise
    except NetworkError as exc:
        logger.error("Order FAILED due to network error: %s", exc)
        raise

    logger.info("Order ACCEPTED: orderId=%s status=%s", response.get("orderId"), response.get("status"))
    return response

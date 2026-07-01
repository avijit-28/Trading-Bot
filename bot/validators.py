"""Validation helpers for order input coming from the CLI.

Kept deliberately independent of the network layer so it can be unit
tested without any API access, and reused by any future interface
(REST API, UI, etc.) on top of the same bot package.
"""

import re

from .exceptions import ValidationError

VALID_SIDES = {"BUY", "SELL"}
VALID_ORDER_TYPES = {"MARKET", "LIMIT", "STOP", "STOP_MARKET", "TWAP"}
SYMBOL_RE = re.compile(r"^[A-Z0-9]{5,20}$")

# Orders that require a limit price to be supplied.
PRICE_REQUIRED_TYPES = {"LIMIT", "STOP"}
# Orders that require a stopPrice (trigger price) to be supplied.
STOP_PRICE_REQUIRED_TYPES = {"STOP", "STOP_MARKET"}


def validate_symbol(symbol: str) -> str:
    if not symbol:
        raise ValidationError("Symbol is required (e.g. BTCUSDT).")
    symbol = symbol.strip().upper()
    if not SYMBOL_RE.match(symbol):
        raise ValidationError(
            f"Invalid symbol format: '{symbol}'. Expected something like 'BTCUSDT'."
        )
    return symbol


def validate_side(side: str) -> str:
    if not side:
        raise ValidationError("Side is required (BUY or SELL).")
    side = side.strip().upper()
    if side not in VALID_SIDES:
        raise ValidationError(f"Invalid side '{side}'. Must be one of {sorted(VALID_SIDES)}.")
    return side


def validate_order_type(order_type: str) -> str:
    if not order_type:
        raise ValidationError("Order type is required (MARKET, LIMIT, STOP, STOP_MARKET).")
    order_type = order_type.strip().upper()
    if order_type not in VALID_ORDER_TYPES:
        raise ValidationError(
            f"Invalid order type '{order_type}'. Must be one of {sorted(VALID_ORDER_TYPES)}."
        )
    return order_type


def validate_quantity(quantity) -> float:
    try:
        qty = float(quantity)
    except (TypeError, ValueError):
        raise ValidationError(f"Quantity must be a number, got '{quantity}'.")
    if qty <= 0:
        raise ValidationError(f"Quantity must be greater than 0, got {qty}.")
    return qty


def validate_price(price, order_type: str):
    """Price is required for LIMIT/STOP orders and, when supplied, must be
    a positive number. Returns None for order types that don't need it."""
    if order_type not in PRICE_REQUIRED_TYPES:
        return None
    if price is None:
        raise ValidationError(f"Price is required for {order_type} orders.")
    try:
        p = float(price)
    except (TypeError, ValueError):
        raise ValidationError(f"Price must be a number, got '{price}'.")
    if p <= 0:
        raise ValidationError(f"Price must be greater than 0, got {p}.")
    return p


def validate_stop_price(stop_price, order_type: str):
    if order_type not in STOP_PRICE_REQUIRED_TYPES:
        return None
    if stop_price is None:
        raise ValidationError(f"Stop price is required for {order_type} orders.")
    try:
        sp = float(stop_price)
    except (TypeError, ValueError):
        raise ValidationError(f"Stop price must be a number, got '{stop_price}'.")
    if sp <= 0:
        raise ValidationError(f"Stop price must be greater than 0, got {sp}.")
    return sp


def validate_twap_params(duration_seconds, num_slices) -> tuple:
    """Validate the extra parameters needed for a TWAP strategy order.

    duration_seconds: total time window over which the order is worked.
    num_slices: how many equal child MARKET orders to split it into.
    """
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError):
        raise ValidationError(f"TWAP duration must be a number of seconds, got '{duration_seconds}'.")
    if duration <= 0:
        raise ValidationError(f"TWAP duration must be greater than 0 seconds, got {duration}.")

    try:
        slices = int(num_slices)
    except (TypeError, ValueError):
        raise ValidationError(f"TWAP slices must be a whole number, got '{num_slices}'.")
    if slices < 2:
        raise ValidationError(f"TWAP slices must be at least 2, got {slices}.")
    if slices > 100:
        raise ValidationError(f"TWAP slices must be 100 or fewer to stay within reasonable rate limits, got {slices}.")

    return duration, slices


def validate_order_input(
    symbol: str,
    side: str,
    order_type: str,
    quantity,
    price=None,
    stop_price=None,
) -> dict:
    """Validate a full order request and return a normalized dict ready to
    be handed to the order-placement layer."""
    clean_symbol = validate_symbol(symbol)
    clean_side = validate_side(side)
    clean_type = validate_order_type(order_type)
    clean_qty = validate_quantity(quantity)
    clean_price = validate_price(price, clean_type)
    clean_stop_price = validate_stop_price(stop_price, clean_type)

    return {
        "symbol": clean_symbol,
        "side": clean_side,
        "type": clean_type,
        "quantity": clean_qty,
        "price": clean_price,
        "stop_price": clean_stop_price,
    }

#!/usr/bin/env python3
"""Command-line entry point for the simplified Binance Futures Testnet bot.

Two ways to use it:

1. Flag mode (scriptable) — pass everything on the command line:
   Market order:
       python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01
   Limit order:
       python cli.py --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.01 --price 70000
   Stop-market order:
       python cli.py --symbol BTCUSDT --side SELL --type STOP_MARKET --quantity 0.01 --stop-price 60000
   TWAP order (splits quantity into N MARKET slices over time — bonus order type):
       python cli.py --symbol BTCUSDT --side BUY --type TWAP --quantity 0.05 --twap-duration 60 --twap-slices 5
   Dry run (no network call, simulated response):
       python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01 --dry-run

2. Interactive mode (guided menu) — just run with no arguments:
       python cli.py
   You'll be walked through symbol / side / type / quantity / price with
   inline validation and re-prompting on bad input.
"""

import argparse
import os
import sys
import time

from bot.client import BinanceFuturesClient
from bot.exceptions import APIError, NetworkError, ValidationError
from bot.logging_config import get_logger, setup_logging
from bot.orders import build_order_summary, build_response_summary, place_order
from bot.twap import run_twap
from bot.validators import (
    validate_order_type,
    validate_order_input,
    validate_price,
    validate_quantity,
    validate_side,
    validate_stop_price,
    validate_symbol,
    validate_twap_params,
)

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass  # python-dotenv is optional; env vars can be set another way

logger = get_logger("cli")


# ---------------------------------------------------------------------- #
# Simple ANSI colors for nicer CLI output. Falls back silently if the
# terminal doesn't support them (or NO_COLOR is set).
# ---------------------------------------------------------------------- #
class _Color:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RESET = "\033[0m"


def _c(text: str, color: str) -> str:
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return text
    return f"{color}{text}{_Color.RESET}"


def _banner(use_testnet: bool) -> None:
    print(_c("=" * 60, _Color.CYAN))
    print(_c(" Binance Futures Trading Bot", _Color.BOLD))
    print(_c(
        f" Network: {'TESTNET' if use_testnet else 'MAINNET (LIVE FUNDS)'}",
        _Color.YELLOW if use_testnet else _Color.RED,
    ))
    print(_c("=" * 60, _Color.CYAN))


# ---------------------------------------------------------------------- #
# Argument parsing (flag mode)
# ---------------------------------------------------------------------- #
def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Place MARKET / LIMIT / STOP / TWAP orders on Binance USDT-M Futures Testnet. "
                    "Run with no arguments for an interactive guided menu.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--symbol", help="Trading pair, e.g. BTCUSDT")
    parser.add_argument("--side", choices=["BUY", "SELL", "buy", "sell"], help="Order side")
    parser.add_argument(
        "--type",
        dest="order_type",
        choices=["MARKET", "LIMIT", "STOP", "STOP_MARKET", "TWAP",
                 "market", "limit", "stop", "stop_market", "twap"],
        help="Order type",
    )
    parser.add_argument("--quantity", help="Order quantity (base asset). For TWAP: total quantity to work.")
    parser.add_argument("--price", default=None, help="Limit price (required for LIMIT / STOP)")
    parser.add_argument(
        "--stop-price", dest="stop_price", default=None, help="Trigger price (required for STOP / STOP_MARKET)"
    )
    parser.add_argument(
        "--twap-duration", dest="twap_duration", default=None,
        help="TWAP: total time window in seconds over which to work the order",
    )
    parser.add_argument(
        "--twap-slices", dest="twap_slices", default=None,
        help="TWAP: number of equal MARKET child orders to split the quantity into",
    )
    parser.add_argument("--testnet", action="store_true", default=True, help="Use Binance Futures Testnet (default: on)")
    parser.add_argument(
        "--mainnet", action="store_true",
        help="Use Binance Futures mainnet instead of testnet (requires real funds — use with care)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Validate and log the request without sending it to Binance (simulated response)",
    )
    parser.add_argument("--api-key", default=os.environ.get("BINANCE_API_KEY"), help="API key (or set BINANCE_API_KEY env var)")
    parser.add_argument(
        "--api-secret", default=os.environ.get("BINANCE_API_SECRET"),
        help="API secret (or set BINANCE_API_SECRET env var)",
    )
    return parser


# ---------------------------------------------------------------------- #
# Interactive guided menu (enhanced CLI UX)
# ---------------------------------------------------------------------- #
def _prompt(label: str, validator, default=None):
    """Ask for input, re-prompting on ValidationError instead of exiting.
    Ctrl+C at any point cleanly aborts."""
    suffix = f" [{default}]" if default is not None else ""
    while True:
        try:
            raw = input(_c(f"{label}{suffix}: ", _Color.CYAN)).strip()
        except (EOFError, KeyboardInterrupt):
            print(_c("\nCancelled.", _Color.YELLOW))
            sys.exit(130)
        if not raw and default is not None:
            raw = str(default)
        try:
            return validator(raw)
        except ValidationError as exc:
            print(_c(f"  x {exc} Try again.", _Color.RED))


def _prompt_choice(label: str, options: list) -> str:
    while True:
        try:
            print(_c(f"{label}", _Color.CYAN))
            for idx, opt in enumerate(options, 1):
                print(f"  {idx}. {opt}")
            raw = input(_c("Choose a number: ", _Color.CYAN)).strip()
        except (EOFError, KeyboardInterrupt):
            print(_c("\nCancelled.", _Color.YELLOW))
            sys.exit(130)
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]
        print(_c(f"  x Enter a number between 1 and {len(options)}.", _Color.RED))


def interactive_menu() -> dict:
    """Walk the user through building a valid order request. Returns a
    dict with the same keys the flag-mode path produces."""
    print(_c("Guided order setup - press Ctrl+C anytime to cancel.\n", _Color.DIM))

    symbol = _prompt("Symbol (e.g. BTCUSDT)", validate_symbol)
    side = _prompt_choice("Side", ["BUY", "SELL"])
    order_type = _prompt_choice("Order type", ["MARKET", "LIMIT", "STOP", "STOP_MARKET", "TWAP"])
    order_type = validate_order_type(order_type)

    result = {"symbol": symbol, "side": side, "order_type": order_type,
              "price": None, "stop_price": None, "twap_duration": None, "twap_slices": None}

    if order_type == "TWAP":
        result["quantity"] = _prompt("Total quantity to work", validate_quantity)
        result["twap_duration"] = _prompt("Duration in seconds", lambda v: validate_twap_params(v, 2)[0], default=60)
        result["twap_slices"] = _prompt(
            "Number of slices", lambda v: validate_twap_params(60, v)[1], default=5
        )
    else:
        result["quantity"] = _prompt("Quantity", validate_quantity)
        if order_type in ("LIMIT", "STOP"):
            result["price"] = _prompt("Price", lambda v: validate_price(v, order_type))
        if order_type in ("STOP", "STOP_MARKET"):
            result["stop_price"] = _prompt("Stop (trigger) price", lambda v: validate_stop_price(v, order_type))

    print()
    return result


def _dry_run_key_check() -> bool:
    """Ask (once) whether to proceed in dry-run mode when no credentials
    are configured - friendlier than just erroring out in interactive mode."""
    try:
        raw = input(_c("No API credentials found. Run in --dry-run mode instead? [Y/n]: ", _Color.YELLOW)).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return raw in ("", "y", "yes")


# ---------------------------------------------------------------------- #
# Dry-run helpers
# ---------------------------------------------------------------------- #
def _simulated_response(symbol, side, order_type, quantity, price, stop_price) -> dict:
    now_ms = int(time.time() * 1000)
    filled_price = price if price is not None else "0.0"
    return {
        "orderId": int(now_ms / 1000),
        "symbol": symbol,
        "status": "NEW" if order_type != "MARKET" else "FILLED",
        "side": side,
        "type": order_type,
        "executedQty": quantity if order_type == "MARKET" else "0",
        "avgPrice": filled_price if order_type == "MARKET" else "0.0",
        "price": price if price is not None else "0",
        "stopPrice": stop_price if stop_price is not None else "0",
        "updateTime": now_ms,
        "_simulated": True,
    }


def _twap_slice_callback(index: int, total: int, response, error):
    if error:
        print(_c(f"  Slice {index}/{total}: FAILED - {error}", _Color.RED))
    else:
        print(_c(
            f"  Slice {index}/{total}: orderId={response.get('orderId')} "
            f"status={response.get('status')} qty={response.get('executedQty')}",
            _Color.GREEN,
        ))


# ---------------------------------------------------------------------- #
# Main
# ---------------------------------------------------------------------- #
def main(argv=None) -> int:
    setup_logging()
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    use_testnet = not args.mainnet
    interactive = argv is None and len(sys.argv) == 1

    _banner(use_testnet)

    try:
        if interactive:
            picked = interactive_menu()
            args.symbol = picked["symbol"]
            args.side = picked["side"]
            args.order_type = picked["order_type"]
            args.quantity = picked["quantity"]
            args.price = picked["price"]
            args.stop_price = picked["stop_price"]
            args.twap_duration = picked["twap_duration"]
            args.twap_slices = picked["twap_slices"]
        else:
            if not args.symbol or not args.side or not args.order_type or not args.quantity:
                print(_c("ERROR: --symbol, --side, --type, and --quantity are required in flag mode "
                          "(or run with no arguments for the guided menu).", _Color.RED))
                return 2

        have_creds = bool(args.api_key and args.api_secret)
        dry_run = args.dry_run

        if not dry_run and not have_creds:
            if interactive and _dry_run_key_check():
                dry_run = True
            else:
                print(_c("ERROR: API key/secret not provided. Use --api-key/--api-secret, set "
                          "BINANCE_API_KEY / BINANCE_API_SECRET, or pass --dry-run.", _Color.RED))
                return 2

        order_type = validate_order_type(args.order_type)

        # ------------------------------------------------------------ #
        # TWAP: multi-order strategy, handled separately from a single
        # place_order() call.
        # ------------------------------------------------------------ #
        if order_type == "TWAP":
            duration, slices = validate_twap_params(
                args.twap_duration or 60, args.twap_slices or 5
            )
            symbol = validate_symbol(args.symbol)
            side = validate_side(args.side)
            quantity = validate_quantity(args.quantity)

            print(f"TWAP: working {quantity} {symbol} {side} across {slices} slices over {duration}s\n")
            logger.info(
                "Starting TWAP via CLI: symbol=%s side=%s qty=%s slices=%s duration=%s dry_run=%s",
                symbol, side, quantity, slices, duration, dry_run,
            )

            if dry_run:
                slice_qty = round(quantity / slices, 8)
                for i in range(1, slices + 1):
                    resp = _simulated_response(symbol, side, "MARKET", slice_qty, None, None)
                    logger.info("[DRY RUN] TWAP slice %d/%d simulated response: %s", i, slices, resp)
                    _twap_slice_callback(i, slices, resp, None)
                print()
                print(_c(f"SUCCESS: TWAP dry run complete - {slices}/{slices} simulated slices.", _Color.GREEN))
                return 0

            client = BinanceFuturesClient(api_key=args.api_key, api_secret=args.api_secret, testnet=use_testnet)
            summary = run_twap(
                client=client, symbol=symbol, side=side, total_quantity=quantity,
                duration_seconds=duration, num_slices=slices, on_slice=_twap_slice_callback,
            )
            print()
            print(_c(
                f"TWAP finished: {summary['slices_ok']}/{summary['slices_total']} slices succeeded, "
                f"filled {summary['filled_quantity']}/{summary['requested_quantity']} {symbol}",
                _Color.CYAN,
            ))
            if summary["slices_failed"] == 0:
                print(_c("SUCCESS: TWAP order fully worked.", _Color.GREEN))
                return 0
            else:
                print(_c(f"PARTIAL: {summary['slices_failed']} slice(s) failed - see log for details.", _Color.YELLOW))
                return 1

        # ------------------------------------------------------------ #
        # Single order: MARKET / LIMIT / STOP / STOP_MARKET
        # ------------------------------------------------------------ #
        if dry_run:
            order = validate_order_input(
                symbol=args.symbol, side=args.side, order_type=args.order_type,
                quantity=args.quantity, price=args.price, stop_price=args.stop_price,
            )
            print(build_order_summary(order))
            logger.info("[DRY RUN] Validated order, no request sent: %s", order)
            response = _simulated_response(
                order["symbol"], order["side"], order["type"], order["quantity"], order["price"], order["stop_price"]
            )
            logger.info("[DRY RUN] Simulated response: %s", response)
        else:
            client = BinanceFuturesClient(api_key=args.api_key, api_secret=args.api_secret, testnet=use_testnet)
            response = place_order(
                client=client, symbol=args.symbol, side=args.side, order_type=args.order_type,
                quantity=args.quantity, price=args.price, stop_price=args.stop_price,
            )

        print()
        print(_c(build_response_summary(response), _Color.CYAN))
        print()
        print(_c("SUCCESS: order placed.", _Color.GREEN))
        return 0

    except ValidationError as exc:
        logger.warning("Validation failed: %s", exc)
        print(_c(f"\nINVALID INPUT: {exc}", _Color.RED))
        return 1
    except APIError as exc:
        logger.error("Binance rejected the order: %s", exc)
        print(_c(f"\nORDER FAILED (Binance API error): {exc}", _Color.RED))
        return 1
    except NetworkError as exc:
        logger.error("Network failure: %s", exc)
        print(_c(f"\nORDER FAILED (network error): {exc}", _Color.RED))
        return 1
    except Exception as exc:  # last-resort safety net
        logger.exception("Unexpected error")
        print(_c(f"\nUNEXPECTED ERROR: {exc}", _Color.RED))
        return 1


if __name__ == "__main__":
    sys.exit(main())

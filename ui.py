#!/usr/bin/env python3
"""Lightweight desktop UI for the trading bot (bonus, optional).

Built with Tkinter (Python's standard library) so there's no extra
dependency to install. It's a thin presentation layer only — it calls
the exact same bot.orders.place_order() / bot.twap.run_twap() functions
as the CLI, so validation, logging, and error handling all behave
identically to the command-line tool.

Run with:
    python ui.py
"""

import os
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

from bot.client import BinanceFuturesClient
from bot.exceptions import APIError, NetworkError, ValidationError
from bot.logging_config import setup_logging
from bot.orders import build_order_summary, build_response_summary, place_order
from bot.twap import run_twap

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


class TradingBotUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Binance Futures Testnet Trading Bot")
        self.geometry("640x620")
        self.resizable(False, False)

        setup_logging()

        self._build_credentials_section()
        self._build_order_section()
        self._build_output_section()

        self._toggle_type_fields()

    # ------------------------------------------------------------ #
    def _build_credentials_section(self):
        frame = ttk.LabelFrame(self, text="Credentials & Network")
        frame.pack(fill="x", padx=10, pady=(10, 5))

        ttk.Label(frame, text="API Key:").grid(row=0, column=0, sticky="w", padx=5, pady=4)
        self.api_key_var = tk.StringVar(value=os.environ.get("BINANCE_API_KEY", ""))
        ttk.Entry(frame, textvariable=self.api_key_var, width=45, show="*").grid(row=0, column=1, padx=5, pady=4)

        ttk.Label(frame, text="API Secret:").grid(row=1, column=0, sticky="w", padx=5, pady=4)
        self.api_secret_var = tk.StringVar(value=os.environ.get("BINANCE_API_SECRET", ""))
        ttk.Entry(frame, textvariable=self.api_secret_var, width=45, show="*").grid(row=1, column=1, padx=5, pady=4)

        self.dry_run_var = tk.BooleanVar(value=not (self.api_key_var.get() and self.api_secret_var.get()))
        ttk.Checkbutton(frame, text="Dry run (no network call, simulated response)",
                         variable=self.dry_run_var).grid(row=2, column=0, columnspan=2, sticky="w", padx=5, pady=4)

    # ------------------------------------------------------------ #
    def _build_order_section(self):
        frame = ttk.LabelFrame(self, text="Order")
        frame.pack(fill="x", padx=10, pady=5)

        ttk.Label(frame, text="Symbol:").grid(row=0, column=0, sticky="w", padx=5, pady=4)
        self.symbol_var = tk.StringVar(value="BTCUSDT")
        ttk.Entry(frame, textvariable=self.symbol_var, width=20).grid(row=0, column=1, sticky="w", padx=5, pady=4)

        ttk.Label(frame, text="Side:").grid(row=0, column=2, sticky="w", padx=5, pady=4)
        self.side_var = tk.StringVar(value="BUY")
        ttk.Combobox(frame, textvariable=self.side_var, values=["BUY", "SELL"], width=10, state="readonly").grid(
            row=0, column=3, padx=5, pady=4
        )

        ttk.Label(frame, text="Type:").grid(row=1, column=0, sticky="w", padx=5, pady=4)
        self.type_var = tk.StringVar(value="MARKET")
        type_box = ttk.Combobox(
            frame, textvariable=self.type_var,
            values=["MARKET", "LIMIT", "STOP", "STOP_MARKET", "TWAP"], width=15, state="readonly",
        )
        type_box.grid(row=1, column=1, sticky="w", padx=5, pady=4)
        type_box.bind("<<ComboboxSelected>>", lambda e: self._toggle_type_fields())

        ttk.Label(frame, text="Quantity:").grid(row=1, column=2, sticky="w", padx=5, pady=4)
        self.qty_var = tk.StringVar()
        ttk.Entry(frame, textvariable=self.qty_var, width=15).grid(row=1, column=3, padx=5, pady=4)

        ttk.Label(frame, text="Price:").grid(row=2, column=0, sticky="w", padx=5, pady=4)
        self.price_var = tk.StringVar()
        self.price_entry = ttk.Entry(frame, textvariable=self.price_var, width=20)
        self.price_entry.grid(row=2, column=1, sticky="w", padx=5, pady=4)

        ttk.Label(frame, text="Stop Price:").grid(row=2, column=2, sticky="w", padx=5, pady=4)
        self.stop_price_var = tk.StringVar()
        self.stop_price_entry = ttk.Entry(frame, textvariable=self.stop_price_var, width=15)
        self.stop_price_entry.grid(row=2, column=3, padx=5, pady=4)

        ttk.Label(frame, text="TWAP duration (s):").grid(row=3, column=0, sticky="w", padx=5, pady=4)
        self.twap_duration_var = tk.StringVar(value="60")
        self.twap_duration_entry = ttk.Entry(frame, textvariable=self.twap_duration_var, width=20)
        self.twap_duration_entry.grid(row=3, column=1, sticky="w", padx=5, pady=4)

        ttk.Label(frame, text="TWAP slices:").grid(row=3, column=2, sticky="w", padx=5, pady=4)
        self.twap_slices_var = tk.StringVar(value="5")
        self.twap_slices_entry = ttk.Entry(frame, textvariable=self.twap_slices_var, width=15)
        self.twap_slices_entry.grid(row=3, column=3, padx=5, pady=4)

        self.submit_btn = ttk.Button(frame, text="Place Order", command=self._on_submit)
        self.submit_btn.grid(row=4, column=0, columnspan=4, pady=10)

    # ------------------------------------------------------------ #
    def _build_output_section(self):
        frame = ttk.LabelFrame(self, text="Output")
        frame.pack(fill="both", expand=True, padx=10, pady=(5, 10))
        self.output = scrolledtext.ScrolledText(frame, height=18, state="disabled", font=("Consolas", 9))
        self.output.pack(fill="both", expand=True, padx=5, pady=5)

    def _log(self, text: str, tag: str = None):
        self.output.configure(state="normal")
        self.output.insert("end", text + "\n")
        self.output.configure(state="disabled")
        self.output.see("end")

    # ------------------------------------------------------------ #
    def _toggle_type_fields(self):
        t = self.type_var.get()
        self.price_entry.configure(state="normal" if t in ("LIMIT", "STOP") else "disabled")
        self.stop_price_entry.configure(state="normal" if t in ("STOP", "STOP_MARKET") else "disabled")
        twap_state = "normal" if t == "TWAP" else "disabled"
        self.twap_duration_entry.configure(state=twap_state)
        self.twap_slices_entry.configure(state=twap_state)

    def _on_submit(self):
        self.submit_btn.configure(state="disabled")
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        threading.Thread(target=self._run_order, daemon=True).start()

    # ------------------------------------------------------------ #
    def _run_order(self):
        try:
            symbol = self.symbol_var.get()
            side = self.side_var.get()
            order_type = self.type_var.get()
            quantity = self.qty_var.get()
            price = self.price_var.get() or None
            stop_price = self.stop_price_var.get() or None
            dry_run = self.dry_run_var.get()

            if not dry_run and not (self.api_key_var.get() and self.api_secret_var.get()):
                self.after(0, lambda: messagebox.showerror(
                    "Missing credentials", "Enter an API key/secret, or check 'Dry run'."
                ))
                return

            if order_type == "TWAP":
                self._run_twap_order(symbol, side, quantity, dry_run)
                return

            if dry_run:
                from bot.validators import validate_order_input

                order = validate_order_input(symbol, side, order_type, quantity, price, stop_price)
                self._log(build_order_summary(order))
                self._log("\n[DRY RUN] No network call made — simulated result below.\n")
                fake = {
                    "orderId": "SIMULATED", "symbol": order["symbol"], "status": "FILLED" if order_type == "MARKET" else "NEW",
                    "side": order["side"], "type": order["type"],
                    "executedQty": order["quantity"] if order_type == "MARKET" else 0,
                    "avgPrice": order["price"] or 0,
                }
                self._log(build_response_summary(fake))
                self._log("\nSUCCESS (dry run).")
                return

            client = BinanceFuturesClient(
                api_key=self.api_key_var.get(), api_secret=self.api_secret_var.get(), testnet=True
            )
            response = place_order(client, symbol, side, order_type, quantity, price, stop_price)
            self._log(build_response_summary(response))
            self._log("\nSUCCESS: order placed on Binance Futures Testnet.")

        except ValidationError as exc:
            self._log(f"INVALID INPUT: {exc}")
        except APIError as exc:
            self._log(f"ORDER FAILED (Binance API error): {exc}")
        except NetworkError as exc:
            self._log(f"ORDER FAILED (network error): {exc}")
        except Exception as exc:  # pragma: no cover - UI safety net
            self._log(f"UNEXPECTED ERROR: {exc}")
        finally:
            self.after(0, lambda: self.submit_btn.configure(state="normal"))

    def _run_twap_order(self, symbol, side, quantity, dry_run):
        from bot.validators import validate_quantity, validate_side, validate_symbol, validate_twap_params

        symbol = validate_symbol(symbol)
        side = validate_side(side)
        qty = validate_quantity(quantity)
        duration, slices = validate_twap_params(self.twap_duration_var.get(), self.twap_slices_var.get())

        self._log(f"TWAP: working {qty} {symbol} {side} across {slices} slices over {duration}s\n")

        if dry_run:
            slice_qty = round(qty / slices, 8)
            for i in range(1, slices + 1):
                self._log(f"  Slice {i}/{slices}: SIMULATED MARKET order for {slice_qty} {symbol}")
            self._log("\nSUCCESS (dry run TWAP).")
            return

        client = BinanceFuturesClient(
            api_key=self.api_key_var.get(), api_secret=self.api_secret_var.get(), testnet=True
        )

        def on_slice(index, total, response, error):
            if error:
                self._log(f"  Slice {index}/{total}: FAILED - {error}")
            else:
                self._log(f"  Slice {index}/{total}: orderId={response.get('orderId')} status={response.get('status')}")

        summary = run_twap(client, symbol, side, qty, duration, slices, on_slice=on_slice)
        self._log(
            f"\nTWAP finished: {summary['slices_ok']}/{summary['slices_total']} slices succeeded, "
            f"filled {summary['filled_quantity']}/{summary['requested_quantity']} {symbol}"
        )


if __name__ == "__main__":
    app = TradingBotUI()
    app.mainloop()

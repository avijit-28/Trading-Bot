"""Unit tests for bot.validators — run with: python -m pytest tests/ -v
(or: python -m unittest discover tests)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot.exceptions import ValidationError
from bot.validators import validate_order_input


class TestValidateOrderInput(unittest.TestCase):
    def test_valid_market_order(self):
        order = validate_order_input("btcusdt", "buy", "market", "0.01")
        self.assertEqual(order["symbol"], "BTCUSDT")
        self.assertEqual(order["side"], "BUY")
        self.assertEqual(order["type"], "MARKET")
        self.assertEqual(order["quantity"], 0.01)
        self.assertIsNone(order["price"])

    def test_valid_limit_order(self):
        order = validate_order_input("ETHUSDT", "SELL", "LIMIT", 0.5, price=3500)
        self.assertEqual(order["price"], 3500.0)

    def test_limit_order_missing_price_raises(self):
        with self.assertRaises(ValidationError):
            validate_order_input("BTCUSDT", "BUY", "LIMIT", 0.01)

    def test_invalid_side_raises(self):
        with self.assertRaises(ValidationError):
            validate_order_input("BTCUSDT", "HOLD", "MARKET", 0.01)

    def test_invalid_order_type_raises(self):
        with self.assertRaises(ValidationError):
            validate_order_input("BTCUSDT", "BUY", "ICEBERG", 0.01)

    def test_negative_quantity_raises(self):
        with self.assertRaises(ValidationError):
            validate_order_input("BTCUSDT", "BUY", "MARKET", -1)

    def test_zero_quantity_raises(self):
        with self.assertRaises(ValidationError):
            validate_order_input("BTCUSDT", "BUY", "MARKET", 0)

    def test_non_numeric_quantity_raises(self):
        with self.assertRaises(ValidationError):
            validate_order_input("BTCUSDT", "BUY", "MARKET", "abc")

    def test_invalid_symbol_raises(self):
        with self.assertRaises(ValidationError):
            validate_order_input("btc-usdt!", "BUY", "MARKET", 0.01)

    def test_stop_market_requires_stop_price(self):
        with self.assertRaises(ValidationError):
            validate_order_input("BTCUSDT", "SELL", "STOP_MARKET", 0.01)

    def test_stop_market_valid(self):
        order = validate_order_input("BTCUSDT", "SELL", "STOP_MARKET", 0.01, stop_price=60000)
        self.assertEqual(order["stop_price"], 60000.0)


if __name__ == "__main__":
    unittest.main()

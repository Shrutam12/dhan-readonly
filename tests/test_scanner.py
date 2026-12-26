import unittest
from unittest import mock

from dhan_readonly import scanner


def quote(o, h, l, ltp):
    return {"last_price": ltp, "ohlc": {"open": o, "high": h, "low": l, "close": 0}}


class FoStocksTest(unittest.TestCase):
    def test_keeps_only_real_nse_stock_futures(self):
        rows = [
            {"EXCH_ID": "NSE", "INSTRUMENT": "FUTSTK", "UNDERLYING_SECURITY_ID": "11", "UNDERLYING_SYMBOL": "AAA"},
            {"EXCH_ID": "NSE", "INSTRUMENT": "FUTSTK", "UNDERLYING_SECURITY_ID": "11", "UNDERLYING_SYMBOL": "AAA"},
            {"EXCH_ID": "NSE", "INSTRUMENT": "FUTSTK", "UNDERLYING_SECURITY_ID": "12", "UNDERLYING_SYMBOL": "011NSETEST"},
            {"EXCH_ID": "NSE", "INSTRUMENT": "EQUITY", "UNDERLYING_SECURITY_ID": "13", "UNDERLYING_SYMBOL": "BBB"},
            {"EXCH_ID": "BSE", "INSTRUMENT": "FUTSTK", "UNDERLYING_SECURITY_ID": "14", "UNDERLYING_SYMBOL": "CCC"},
        ]
        self.assertEqual(scanner.fo_stocks(rows), {11: "AAA"})


class ScanTest(unittest.TestCase):
    def run_scan(self, quotes, tol=0.0):
        with mock.patch.object(scanner, "fetch_ohlc", return_value=quotes), \
             mock.patch.object(scanner, "get_access_token", return_value="T"), \
             mock.patch.object(scanner, "get_client_id", return_value="C"):
            high, low, _ = scanner.scan({1: "ONE", 2: "TWO", 3: "THREE"}, tol)
        return [r[0] for r in high], [r[0] for r in low]

    def test_open_high_and_open_low(self):
        quotes = {1: quote(100, 100, 95, 96), 2: quote(100, 105, 100, 104), 3: quote(100, 105, 95, 101)}
        self.assertEqual(self.run_scan(quotes), (["ONE"], ["TWO"]))

    def test_flat_and_untraded_stocks_are_skipped(self):
        quotes = {1: quote(100, 100, 100, 100), 2: quote(0, 0, 0, 0)}
        self.assertEqual(self.run_scan(quotes), ([], []))

    def test_tolerance(self):
        quotes = {1: quote(100, 100.04, 95, 96)}
        self.assertEqual(self.run_scan(quotes), ([], []))
        self.assertEqual(self.run_scan(quotes, tol=0.05), (["ONE"], []))


if __name__ == "__main__":
    unittest.main()

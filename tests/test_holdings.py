import contextlib
import io
import unittest
from unittest import mock

from dhan_readonly import holdings


class HoldingsTest(unittest.TestCase):
    def run_main(self, status, data):
        out = io.StringIO()
        with mock.patch.object(holdings, "get_access_token", return_value="T"), \
             mock.patch.object(holdings, "http_json", return_value=(status, data)), \
             contextlib.redirect_stdout(out):
            code = holdings.main()
        return code, out.getvalue()

    def test_totals(self):
        code, out = self.run_main(200, [
            {"tradingSymbol": "AAA", "totalQty": 10, "avgCostPrice": 100, "lastTradedPrice": 110}])
        self.assertEqual(code, 0)
        self.assertIn("1,100.00", out)
        self.assertIn("10.00%", out)

    def test_empty(self):
        self.assertEqual(self.run_main(200, []), (0, "No holdings.\n"))

    def test_api_error_returns_1(self):
        self.assertEqual(self.run_main(401, {"errorCode": "DH-901"})[0], 1)


if __name__ == "__main__":
    unittest.main()

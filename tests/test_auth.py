import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dhan_readonly import auth as dhan_auth


class ExtractTokenIdTest(unittest.TestCase):
    def test_full_redirect_url(self):
        self.assertEqual(dhan_auth.extract_token_id("http://127.0.0.1:8765/?tokenId=abc123"), "abc123")

    def test_request_path(self):
        self.assertEqual(dhan_auth.extract_token_id("/?tokenId=xyz"), "xyz")

    def test_bare_token(self):
        self.assertEqual(dhan_auth.extract_token_id("  tok-9  "), "tok-9")

    def test_url_without_token(self):
        self.assertIsNone(dhan_auth.extract_token_id("https://example.com/?foo=bar"))


class ParseExpiryTest(unittest.TestCase):
    def test_naive_time_is_ist(self):
        dt = dhan_auth.parse_expiry("2026-10-25T09:00:00")
        self.assertEqual(dt.utcoffset(), timedelta(hours=5, minutes=30))

    def test_bad_value_falls_back(self):
        now = datetime(2026, 10, 24, tzinfo=timezone.utc)
        self.assertEqual(dhan_auth.parse_expiry("garbage", now), now + timedelta(hours=23))


class TotpTest(unittest.TestCase):
    # RFC 6238 test vector: secret "12345678901234567890", T=59 -> 94287082 (8 digits)
    SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"

    def test_rfc_vector_8_digits(self):
        self.assertEqual(dhan_auth.totp_code(self.SECRET, for_time=59, digits=8), "94287082")

    def test_rfc_vector_6_digits_lowercase_spaces(self):
        self.assertEqual(dhan_auth.totp_code("gezd gnbv gy3t qojq gezd gnbv gy3t qojq", for_time=59), "287082")


class CachedTokenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = dhan_auth.TOKEN_FILE
        dhan_auth.TOKEN_FILE = Path(self.tmp.name) / "tok.json"

    def tearDown(self):
        dhan_auth.TOKEN_FILE = self.orig
        self.tmp.cleanup()

    def write(self, expiry):
        dhan_auth.TOKEN_FILE.write_text(json.dumps({"accessToken": "T", "expiryTime": expiry}))

    def test_valid_token_is_reused(self):
        now = datetime(2026, 10, 24, 10, 0, tzinfo=timezone.utc)
        self.write((now + timedelta(hours=5)).isoformat())
        self.assertEqual(dhan_auth.load_cached_token(now)["accessToken"], "T")

    def test_token_near_expiry_is_ignored(self):
        now = datetime(2026, 10, 24, 10, 0, tzinfo=timezone.utc)
        self.write((now + timedelta(minutes=10)).isoformat())
        self.assertIsNone(dhan_auth.load_cached_token(now))

    def test_missing_file(self):
        self.assertIsNone(dhan_auth.load_cached_token())


if __name__ == "__main__":
    unittest.main()

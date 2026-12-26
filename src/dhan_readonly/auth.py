"""DhanHQ login helper (docs: /api/v2/guides/authentication).

Order of preference in get_access_token():
  1. Cached token in .dhan_token.json that is not near expiry
  2. TOTP auto-login (DHAN_PIN + DHAN_TOTP_SECRET in .env) - fully automatic, no browser
  3. DHAN_ACCESS_TOKEN pasted by hand from Dhan Web (valid 24h)
  4. API Key & Secret browser login (below)

API Key flow:
  1. POST auth.dhan.co/app/generate-consent      -> consentAppId
  2. Browser: auth.dhan.co/login/consentApp-login -> redirect to {Redirect URL}/?tokenId=...
  3. POST auth.dhan.co/app/consumeApp-consent     -> accessToken (valid ~24h)

Tokens from TOTP / API-key login are cached in .dhan_token.json and reused until close to expiry.

Usage:
  dhan-login            # login if needed, then test with GET /v2/profile
  dhan-login --force    # always do a fresh login
  dhan-login --manual   # paste the redirected URL yourself (if Redirect URL is not localhost)

From other scripts:
  from dhan_readonly import get_access_token, get_client_id
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AUTH_BASE = "https://auth.dhan.co"
API_BASE = "https://api.dhan.co/v2"
# .env and the token cache live in DHAN_HOME, or in the folder you run the command from.
HERE = Path(os.environ.get("DHAN_HOME") or Path.cwd())
ENV_FILE = HERE / ".env"
TOKEN_FILE = HERE / ".dhan_token.json"
IST = timezone(timedelta(hours=5, minutes=30))
# Refresh a little before the real expiry so a running bot never uses a dead token.
EXPIRY_MARGIN = timedelta(minutes=30)


class DhanAuthError(Exception):
    pass


def load_env(path=ENV_FILE):
    """Minimal .env reader (KEY=VALUE lines). Real environment variables win."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def require_env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise DhanAuthError(f"{name} is missing. Put it in {ENV_FILE.name} (see .env.example).")
    return value


def get_client_id():
    load_env()
    return require_env("DHAN_CLIENT_ID")


def http_json(method, url, headers=None):
    req = urllib.request.Request(url, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(body)
        except json.JSONDecodeError:
            return e.code, {"raw": body}


def parse_expiry(value, now=None):
    """Dhan returns an ISO timestamp. If it has no timezone, it is IST."""
    now = now or datetime.now(timezone.utc)
    if value:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=IST)
        except ValueError:
            pass
    return now + timedelta(hours=23)  # unknown format: assume a bit under 24h


def extract_token_id(url_or_query):
    """Get tokenId from a full redirect URL, a query string, or a bare tokenId."""
    text = url_or_query.strip()
    parsed = urllib.parse.urlparse(text)
    query = parsed.query or (text.lstrip("?") if "=" in text else "")
    if query:
        values = urllib.parse.parse_qs(query).get("tokenId")
        return values[0] if values else None
    return text or None


def load_cached_token(now=None):
    now = now or datetime.now(timezone.utc)
    if not TOKEN_FILE.exists():
        return None
    try:
        data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
        expiry = parse_expiry(data.get("expiryTime"), now)
    except (json.JSONDecodeError, OSError):
        return None
    if data.get("accessToken") and expiry - EXPIRY_MARGIN > now:
        return data
    return None


def save_token(data):
    # 0600: only the owner can read the token (Windows ignores the mode bits).
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def generate_consent(client_id, api_key, api_secret):
    url = f"{AUTH_BASE}/app/generate-consent?client_id={urllib.parse.quote(client_id)}"
    status, body = http_json("POST", url, {"app_id": api_key, "app_secret": api_secret})
    consent_id = body.get("consentAppId")
    if status != 200 or not consent_id:
        raise DhanAuthError(f"generate-consent failed ({status}): {body}")
    return consent_id


def consume_consent(token_id, api_key, api_secret):
    url = f"{AUTH_BASE}/app/consumeApp-consent?tokenId={urllib.parse.quote(token_id)}"
    headers = {"app_id": api_key, "app_secret": api_secret}
    status, body = http_json("POST", url, headers)
    if status in (404, 405):  # docs list POST but the curl sample is a GET
        status, body = http_json("GET", url, headers)
    if status != 200 or not body.get("accessToken"):
        raise DhanAuthError(f"consume-consent failed ({status}): {body}")
    return body


def wait_for_token_id(redirect_url, login_url, timeout=300):
    """Run a tiny local server on the Redirect URL's host/port and catch ?tokenId=."""
    target = urllib.parse.urlparse(redirect_url)
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            token_id = extract_token_id(self.path)
            if token_id:
                result["tokenId"] = token_id
                msg = "Dhan login done. You can close this tab and go back to the terminal."
            else:
                msg = "No tokenId found in this URL."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(msg.encode("utf-8"))

        def log_message(self, *args):
            pass

    server = HTTPServer((target.hostname, target.port or 80), Handler)
    server.timeout = 1
    print(f"Opening Dhan login in your browser...\n  {login_url}")
    threading.Timer(0.5, webbrowser.open, args=(login_url,)).start()
    deadline = datetime.now() + timedelta(seconds=timeout)
    try:
        while "tokenId" not in result and datetime.now() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if "tokenId" not in result:
        raise DhanAuthError("Timed out waiting for the browser redirect. Try --manual.")
    return result["tokenId"]


def is_local(url):
    host = urllib.parse.urlparse(url).hostname or ""
    return host in ("127.0.0.1", "localhost")


def login(manual=False):
    load_env()
    client_id = require_env("DHAN_CLIENT_ID")
    api_key = require_env("DHAN_API_KEY")
    api_secret = require_env("DHAN_API_SECRET")
    redirect_url = os.environ.get("DHAN_REDIRECT_URL", "http://127.0.0.1:8765").strip()

    consent_id = generate_consent(client_id, api_key, api_secret)
    login_url = f"{AUTH_BASE}/login/consentApp-login?consentAppId={urllib.parse.quote(consent_id)}"

    if manual or not is_local(redirect_url):
        print(f"Open this URL, log in, then copy the address you land on:\n  {login_url}")
        webbrowser.open(login_url)
        token_id = extract_token_id(input("Paste the redirected URL (or just the tokenId): "))
        if not token_id:
            raise DhanAuthError("No tokenId found in what you pasted.")
    else:
        token_id = wait_for_token_id(redirect_url, login_url)

    data = consume_consent(token_id, api_key, api_secret)
    save_token(data)
    return data


def totp_code(secret, for_time=None, digits=6, step=30):
    """RFC 6238 TOTP (SHA1), same as Google Authenticator."""
    key = base64.b32decode(secret.replace(" ", "").upper() + "=" * (-len(secret.replace(" ", "")) % 8))
    counter = int((for_time if for_time is not None else datetime.now(timezone.utc).timestamp()) // step)
    digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF
    return str(value % 10 ** digits).zfill(digits)


def totp_configured():
    return bool(os.environ.get("DHAN_PIN", "").strip() and os.environ.get("DHAN_TOTP_SECRET", "").strip())


def login_totp():
    """POST auth.dhan.co/app/generateAccessToken with PIN + TOTP. Dhan allows one token per 2 minutes."""
    client_id = require_env("DHAN_CLIENT_ID")
    query = urllib.parse.urlencode({
        "dhanClientId": client_id,
        "pin": require_env("DHAN_PIN"),
        "totp": totp_code(require_env("DHAN_TOTP_SECRET")),
    })
    status, body = http_json("POST", f"{AUTH_BASE}/app/generateAccessToken?{query}")
    if status != 200 or not body.get("accessToken"):
        raise DhanAuthError(f"TOTP login failed ({status}): {body}")
    save_token(body)
    return body


def get_access_token(force=False, manual=False):
    """Return a valid access token, logging in through the browser only when needed."""
    load_env()
    if not force:
        cached = load_cached_token()
        if cached:
            return cached["accessToken"]
    if totp_configured():
        return login_totp()["accessToken"]
    manual_token = os.environ.get("DHAN_ACCESS_TOKEN", "").strip()
    if manual_token:  # token generated by hand on Dhan Web (valid 24h)
        return manual_token
    return login(manual=manual)["accessToken"]


def get_profile(token):
    return http_json("GET", f"{API_BASE}/profile", {"access-token": token, "Accept": "application/json"})


def main():
    parser = argparse.ArgumentParser(description="Log in to DhanHQ and check the token")
    parser.add_argument("--force", action="store_true", help="ignore the cached token and log in again")
    parser.add_argument("--manual", action="store_true", help="paste the redirected URL instead of using a local server")
    args = parser.parse_args()
    try:
        token = get_access_token(force=args.force, manual=args.manual)
    except DhanAuthError as e:
        print(f"ERROR: {e}")
        return 1
    status, profile = get_profile(token)
    cached = load_cached_token()
    if cached and cached["accessToken"] == token:
        print(f"Token OK (auto login), expires: {cached.get('expiryTime')}")
    else:
        print("Using DHAN_ACCESS_TOKEN from .env (generated on Dhan Web, valid 24h)")
    print(f"GET /v2/profile -> {status}")
    print(json.dumps(profile, indent=2))
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())

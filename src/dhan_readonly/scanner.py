"""List NSE F&O stocks where Open == High (bearish sign) or Open == Low (bullish sign).

Steps:
  1. Download Dhan's instrument master and collect every NSE FUTSTK underlying (= F&O stock).
  2. POST /v2/marketfeed/ohlc for those stocks on NSE_EQ (max 1000 per request, 1 request/sec).
  3. Print the stocks where open equals high or open equals low.

Read-only: this script never places orders.

Usage:
  dhan-scan               # exact match (open == high / open == low)
  dhan-scan --tol 0.05    # allow 0.05% difference
"""

import argparse
import csv
import io
import json
import sys
import time
import urllib.error
import urllib.request

from .auth import API_BASE, get_access_token, get_client_id

MASTER_URL = "https://images.dhan.co/api-data/api-scrip-master-detailed.csv"


MASTER_FIELDS = ("EXCH_ID", "SEGMENT", "SECURITY_ID", "INSTRUMENT", "UNDERLYING_SECURITY_ID",
                 "UNDERLYING_SYMBOL", "TICK_SIZE", "SM_LOWER_LIMIT", "SM_UPPER_LIMIT")


def load_master():
    """Stream Dhan's instrument master (~35 MB, 200k rows) and keep only the NSE rows we need.

    Streaming keeps memory small (the full file as dicts needs 600+ MB, too much for a 1 GB server).
    """
    rows = []
    with urllib.request.urlopen(MASTER_URL, timeout=120) as resp:
        for row in csv.DictReader(io.TextIOWrapper(resp, encoding="utf-8", errors="replace")):
            if row.get("EXCH_ID") == "NSE" and (row.get("INSTRUMENT") == "FUTSTK" or row.get("SEGMENT") == "E"):
                rows.append({k: row.get(k) or "" for k in MASTER_FIELDS})
    return rows


def fo_stocks(rows=None):
    """Return {nse_eq_security_id: symbol} for all NSE stock futures underlyings."""
    stocks = {}
    for row in rows if rows is not None else load_master():
        if row.get("EXCH_ID") == "NSE" and row.get("INSTRUMENT") == "FUTSTK":
            sid = row.get("UNDERLYING_SECURITY_ID", "").strip()
            symbol = row.get("UNDERLYING_SYMBOL", "").strip()
            if sid.isdigit() and "NSETEST" not in symbol:  # skip NSE dummy test scrips
                stocks[int(sid)] = symbol
    return stocks


def fetch_ohlc(ids, token, client_id):
    result = {}
    ids = list(ids)
    for i in range(0, len(ids), 1000):
        if i:
            time.sleep(1.1)  # market quote limit: 1 request per second
        data = _post_ohlc(ids[i:i + 1000], token, client_id)
        for sid, q in data.get("data", {}).get("NSE_EQ", {}).items():
            result[int(sid)] = q
    if len(result) < 0.9 * len(ids):
        print(f"WARNING: quotes for only {len(result)} of {len(ids)} stocks.", file=sys.stderr)
    return result


def _post_ohlc(batch, token, client_id, tries=3):
    """POST /marketfeed/ohlc with retries (1 req/s limit). Raises RuntimeError with the reason."""
    body = json.dumps({"NSE_EQ": batch}).encode()
    last = ""
    for attempt in range(tries):
        if attempt:
            time.sleep(1.5)
        req = urllib.request.Request(
            f"{API_BASE}/marketfeed/ohlc", data=body, method="POST",
            headers={"access-token": token, "client-id": client_id,
                     "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
            if data.get("status", "success") == "success" and data.get("data"):
                return data
            last = f"unexpected response: {str(data)[:300]}"
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}"
            if e.code in (400, 401, 403):
                break  # bad request or token: retrying will not help
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            last = f"{type(e).__name__}: {e}"
    raise RuntimeError(f"/marketfeed/ohlc failed: {last}")


def scan(stocks, tol_pct=0.0):
    """Return (open_high, open_low) lists of (symbol, open, high, low, ltp, security_id)."""
    quotes = fetch_ohlc(stocks, get_access_token(), get_client_id())
    open_high, open_low = [], []
    for sid, q in quotes.items():
        o = q.get("ohlc", {})
        op, hi, lo = o.get("open", 0), o.get("high", 0), o.get("low", 0)
        ltp = q.get("last_price", 0) or 0
        if op <= 0 or ltp <= 0:
            continue
        tol = op * tol_pct / 100
        row = (stocks.get(sid, sid), op, hi, lo, ltp, sid)
        if abs(op - hi) <= tol and abs(op - lo) > tol:  # skip flat stocks (open == high == low)
            open_high.append(row)
        if abs(op - lo) <= tol and abs(op - hi) > tol:
            open_low.append(row)
    return open_high, open_low, len(quotes)


def main():
    ap = argparse.ArgumentParser(description="List NSE F&O stocks with Open=High or Open=Low")
    ap.add_argument("--tol", type=float, default=0.0, help="allowed difference in percent (default 0 = exact)")
    args = ap.parse_args()

    stocks = fo_stocks()
    open_high, open_low, n_quotes = scan(stocks, args.tol)

    def show(title, rows):
        print(f"\n{title} ({len(rows)})")
        print(f"{'Symbol':<16}{'Open':>11}{'High':>11}{'Low':>11}{'LTP':>11}{'Chg%':>8}")
        for sym, op, hi, lo, ltp, _ in sorted(rows, key=lambda r: r[0]):
            print(f"{sym:<16}{op:>11.2f}{hi:>11.2f}{lo:>11.2f}{ltp:>11.2f}{(ltp - op) / op * 100:>7.2f}%")

    print(f"F&O stocks: {len(stocks)}, quotes received: {n_quotes}")
    show("OPEN = HIGH  (sellers in control, bearish)", open_high)
    show("OPEN = LOW   (buyers in control, bullish)", open_low)
    return 0


if __name__ == "__main__":
    sys.exit(main())

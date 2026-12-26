"""Show Dhan demat holdings with invested value and P&L (read-only, GET /v2/holdings)."""

import sys

from .auth import API_BASE, DhanAuthError, get_access_token, http_json


def main():
    try:
        token = get_access_token()
    except DhanAuthError as e:
        print(f"ERROR: {e}")
        return 1
    status, data = http_json("GET", f"{API_BASE}/holdings", {"access-token": token, "Accept": "application/json"})
    if status != 200 or not isinstance(data, list):
        # Dhan returns an error object (e.g. no holdings, DH-9xx) instead of a list
        print(f"GET /v2/holdings -> {status}: {data}")
        return 0 if status == 200 else 1
    if not data:
        print("No holdings.")
        return 0

    print(f"{'Symbol':<16}{'Qty':>6}{'Avg':>11}{'LTP':>11}{'Invested':>13}{'Current':>13}{'P&L':>12}{'P&L%':>8}")
    total_inv = total_cur = 0.0
    for h in sorted(data, key=lambda h: h.get("tradingSymbol", "")):
        qty = h.get("totalQty", 0) or 0
        avg = h.get("avgCostPrice", 0) or 0
        ltp = h.get("lastTradedPrice", 0) or 0
        inv, cur = qty * avg, qty * ltp
        pnl = cur - inv
        pct = pnl / inv * 100 if inv else 0
        total_inv += inv
        total_cur += cur
        print(f"{h.get('tradingSymbol', '?'):<16}{qty:>6}{avg:>11.2f}{ltp:>11.2f}{inv:>13,.2f}{cur:>13,.2f}{pnl:>12,.2f}{pct:>7.2f}%")
    total_pnl = total_cur - total_inv
    total_pct = total_pnl / total_inv * 100 if total_inv else 0
    print("-" * 90)
    print(f"{'TOTAL':<44}{total_inv:>13,.2f}{total_cur:>13,.2f}{total_pnl:>12,.2f}{total_pct:>7.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())

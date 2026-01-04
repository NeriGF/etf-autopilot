import os
import sys
import math
import json
import requests
from datetime import datetime, timezone

BASE_URL_DEFAULT = "https://paper-api.alpaca.markets"

def env(name: str, default: str | None = None, required: bool = False) -> str:
    v = os.getenv(name, default)
    if required and (v is None or v.strip() == ""):
        raise RuntimeError(f"Missing required env var: {name}")
    return v

def alpaca_headers() -> dict:
    return {
        "APCA-API-KEY-ID": env("ALPACA_API_KEY", required=True),
        "APCA-API-SECRET-KEY": env("ALPACA_API_SECRET", required=True),
        "accept": "application/json",
        "content-type": "application/json",
    }

def get_account(base_url: str) -> dict:
    r = requests.get(f"{base_url}/v2/account", headers=alpaca_headers(), timeout=30)
    r.raise_for_status()
    return r.json()

def place_notional_order(base_url: str, symbol: str, notional: float) -> dict:
    # Alpaca supports notional orders for fractional trading (dollar-based)
    payload = {
        "symbol": symbol,
        "notional": round(notional, 2),
        "side": "buy",
        "type": "market",
        "time_in_force": "day",
    }
    r = requests.post(f"{base_url}/v2/orders", headers=alpaca_headers(), data=json.dumps(payload), timeout=30)
    r.raise_for_status()
    return r.json()

def main() -> int:
    base_url = env("ALPACA_BASE_URL", BASE_URL_DEFAULT)
    min_invest = float(env("MIN_INVEST", "10"))
    max_per_run = float(env("MAX_PER_RUN", "500"))  # safety cap
    dry_run = env("DRY_RUN", "false").lower() == "true"

    # Allocation
    sym1 = env("ETF_1", "VTI")
    sym2 = env("ETF_2", "SCHD")
    w1 = float(env("WEIGHT_1", "0.70"))
    w2 = float(env("WEIGHT_2", "0.30"))

    if not math.isclose(w1 + w2, 1.0, abs_tol=1e-6):
        raise RuntimeError(f"Weights must sum to 1.0. Got {w1+w2}")

    acct = get_account(base_url)

    # Alpaca returns strings
    cash = float(acct.get("cash", "0") or "0")
    status = acct.get("status", "")
    now = datetime.now(timezone.utc).isoformat()

    print(f"[{now}] status={status} cash={cash:.2f} base_url={base_url}")

    investable = min(cash, max_per_run)

    if investable < min_invest:
        print(f"[{now}] Skip: investable cash {investable:.2f} < MIN_INVEST {min_invest:.2f}")
        return 0

    amt1 = investable * w1
    amt2 = investable * w2

    # Round to cents and avoid tiny orders
    amt1 = round(amt1, 2)
    amt2 = round(amt2, 2)

    # Adjust rounding so total matches investable (within cents)
    diff = round(investable - (amt1 + amt2), 2)
    amt1 = round(amt1 + diff, 2)

    plan = {sym1: amt1, sym2: amt2}
    print(f"[{now}] Plan: invest {investable:.2f} -> {plan} (dry_run={dry_run})")

    if dry_run:
        return 0

    results = []
    if amt1 >= min_invest:
        results.append(place_notional_order(base_url, sym1, amt1))
    else:
        print(f"[{now}] Skip {sym1}: {amt1:.2f} < MIN_INVEST")

    if amt2 >= min_invest:
        results.append(place_notional_order(base_url, sym2, amt2))
    else:
        print(f"[{now}] Skip {sym2}: {amt2:.2f} < MIN_INVEST")

    for o in results:
        print(f"[{now}] Order: id={o.get('id')} symbol={o.get('symbol')} notional={o.get('notional')} status={o.get('status')}")

    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return_code = 1
        raise SystemExit(return_code)

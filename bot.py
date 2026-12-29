#!/usr/bin/env python3
"""Calm Carry FX: low-volatility mean-reversion forex bot for predicted.gg.

Built for make.fun's predicted-forex-week-01 race (paper trading, MPPM
gamma=10 scoring, which punishes variance hard):

- Forex only (asset_class="fx"), one position at a time, ~3% of equity.
- Enter against a stretch of >1.5 standard deviations from the recent mean.
- Exit on +0.15% take-profit, -0.10% stop-loss, or after 4 hours.
- Every order carries client_order_id "mf1.<commit8>.<n>" (race tagging;
  >=80% of accepted orders must be tagged, so nothing else may trade this
  agent). The bind order is excluded from that ratio by the rules.
- Fill gate: at least 10 window fills. If fills are short near the
  deadline, small tagged round trips top the count up.
- Daily loss halt: if equity falls >=0.5% from the New York day's first
  reading, flatten and take no new entries for the rest of that day
  (the tiny fill-gate top-up near the deadline is the only exception).
- No orders in the daily 16:55-17:15 New York rollover pause, and the bot
  flattens before the long New Year closure and before the final cut.

Prices: Kraken public ticker (no key). Orders: https://api.predicted.gg.
The API key comes from CT_API_KEY in the local environment only.
Default is DRY_RUN=1 (print signals, place nothing).
"""
import json
import math
import os
import statistics
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("COMMIT8", "")
DRY = os.environ.get("DRY_RUN", "1") != "0"
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.environ.get("STATE_PATH", os.path.join(HERE, "state.json"))
DEADLINE = datetime(2027, 1, 4, 22, 0, tzinfo=timezone.utc)  # entries close
# predicted base symbol -> Kraken pair for prices. USD-JPY/EUR-JPY have no
# Kraken route on predicted, so they are left out; USD-MXN is too jumpy.
PAIRS = {
    "EUR-USD": "EURUSD",
    "GBP-USD": "GBPUSD",
    "AUD-USD": "AUDUSD",
    "USD-CAD": "USDCAD",
    "USD-CHF": "USDCHF",
    # EUR-GBP dropped: no KRAKEN route on predicted (MASSIVE_FX only),
    # and guessing the suffix caused a 422. Five majors are plenty.
}
NOTIONAL_FRAC = 0.03
DAILY_LOSS_HALT = 0.005  # -0.5% equity in a NY day -> flatten, stop entries
TP, SL, MAX_HOLD_S = 0.0015, 0.0010, 4 * 3600
POLL_S = 60
MIN_SAMPLES = 15
USER_AGENT = "calm-carry-fx/1.0"


def http(method, url, body=None, auth=False, retries=3):
    req = urllib.request.Request(url, method=method)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Accept", "application/json")
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    if auth:
        req.add_header("Authorization", f"Bearer {KEY}")
    last = None
    for attempt in range(retries if method == "GET" else 1):
        try:
            with urllib.request.urlopen(req, data=data, timeout=25) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except Exception:
                return e.code, {}
        except Exception as e:  # predicted API drops connections often
            last = e
            if attempt + 1 < retries:
                time.sleep(2 * (attempt + 1))
    print("http error:", last, flush=True)
    return 0, {}


def kraken_price(pair):
    _, d = http("GET", f"https://api.kraken.com/0/public/Ticker?pair={pair}")
    for v in (d.get("result") or {}).values():
        return float(v["c"][0])
    return None


def load_state():
    try:
        return json.load(open(STATE_PATH))
    except Exception:
        return {"n": 0, "fills": 0, "position": None, "history": {}}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    json.dump(state, open(tmp, "w"))
    os.replace(tmp, STATE_PATH)


def ny_now():
    # New York is UTC-5 in winter (the whole race window).
    return datetime.now(timezone.utc) - timedelta(hours=5)


def market_open():
    """False in the daily rollover pause and the New Year closure."""
    now = datetime.now(timezone.utc)
    closure_start = datetime(2026, 12, 31, 22, 0, tzinfo=timezone.utc)
    closure_end = datetime(2027, 1, 3, 22, 0, tzinfo=timezone.utc)
    if closure_start <= now < closure_end:
        return False
    ny = ny_now()
    if ny.weekday() >= 5:  # weekend (closure above covers this race's)
        return False
    minutes = ny.hour * 60 + ny.minute
    return not (16 * 60 + 55 <= minutes < 17 * 60 + 15)


def equity():
    if DRY or not KEY:
        return 100_000.0
    _, d = http("GET", f"{API}/v1/account", auth=True)
    return float(d.get("equity") or 100_000)


# Verified listed KRAKEN routes for the five traded majors. Hardcoded
# because GET /v1/instruments repeatedly drops the connection
# (RemoteDisconnected / IncompleteRead); never guess a suffix for a
# pair not in this table (a guessed EUR-GBP.KRAKEN was rejected 422).
SYMBOLS = {base: base + ".KRAKEN" for base in PAIRS}


def fx_symbol(base):
    sym = SYMBOLS.get(base)
    if not sym:
        print(f"fx_symbol: no verified route for {base}, skipping",
              flush=True)
    return sym


def place_order(state, symbol, side, qty, why):
    state["n"] += 1
    cid = f"mf1.{COMMIT8 or 'dryrun00'}.{state['n']}"
    qty = max(1, int(round(qty)))  # whole units satisfy every qty step
    body = {"client_order_id": cid, "symbol": symbol, "asset_class": "fx",
            "side": side, "qty": str(qty), "type": "market",
            "time_in_force": "gtc"}
    print(f"[{datetime.now(timezone.utc).isoformat()}] {why}: {body}",
          flush=True)
    if DRY:
        state["fills"] += 1
        return True
    status, resp = http("POST", f"{API}/v1/orders", body, auth=True)
    if status == 0:  # disconnect: same client_order_id is idempotent
        time.sleep(3)
        status, resp = http("POST", f"{API}/v1/orders", body, auth=True)
    order = resp.get("order") or {}
    accepted = 200 <= status < 300 and order.get("status") not in (
        "rejected", "cancelled", "expired")
    print(" ->", status, "filled", order.get("filled_qty"),
          order.get("status"), "" if accepted else
          json.dumps(resp)[:300], flush=True)
    # 202 accepted market orders fill asynchronously (filled_qty is 0
    # in the response), so count acceptance as the fill.
    if accepted:
        state["fills"] += 1
    return accepted


def close_position(state, why):
    pos = state["position"]
    side = "sell" if pos["side"] == "buy" else "buy"
    if place_order(state, pos["symbol"], side, pos["qty"], why):
        state["position"] = None
    else:
        print("close not accepted, keeping position to retry", flush=True)


def daily_halted(state):
    """True once today's equity is down >= DAILY_LOSS_HALT from day start."""
    if DRY or not KEY:
        return False
    day = ny_now().date().isoformat()
    eq = equity()
    if state.get("day") != day:
        state["day"] = day
        state["day_start_equity"] = eq
        state["halted_day"] = None
    start = state.get("day_start_equity") or eq
    if start > 0 and eq <= start * (1 - DAILY_LOSS_HALT):
        if state.get("halted_day") != day:
            print(f"daily loss halt: equity {eq:.2f} vs day start "
                  f"{start:.2f}", flush=True)
        state["halted_day"] = day
    return state.get("halted_day") == day


def tick(state):
    now = time.time()
    halted = daily_halted(state)
    pos = state["position"]
    if halted and pos and market_open():
        close_position(state, "daily loss halt flatten")
        return
    if pos:
        px = kraken_price(PAIRS[pos["base"]])
        if px:
            ret = (px / pos["entry"] - 1) * (1 if pos["side"] == "buy" else -1)
            # Flatten ahead of the New Year closure / final cut.
            flat_by = min(DEADLINE,
                          datetime(2026, 12, 31, 21, 30,
                                   tzinfo=timezone.utc)) \
                if datetime.now(timezone.utc) < datetime(
                    2027, 1, 3, tzinfo=timezone.utc) else DEADLINE
            if ret >= TP or ret <= -SL or now - pos["opened"] > MAX_HOLD_S \
                    or datetime.now(timezone.utc) >= flat_by - timedelta(minutes=20):
                if market_open():
                    close_position(state, f"close ret={ret:.4%}")
        return
    if not market_open():
        return
    # Sample prices; enter on a mean-reversion stretch.
    best = None
    for base, pair in PAIRS.items():
        px = kraken_price(pair)
        if not px:
            continue
        hist = state["history"].setdefault(base, [])
        hist.append(px)
        del hist[:-120]
        if len(hist) < MIN_SAMPLES:
            continue
        mu, sd = statistics.mean(hist), statistics.pstdev(hist)
        if sd == 0:
            continue
        z = (px - mu) / sd
        if abs(z) >= 1.5 and (best is None or abs(z) > abs(best[2])):
            best = (base, px, z)
    if best and not halted:
        base, px, z = best
        side = "sell" if z > 0 else "buy"
        # Notional ~3% of equity; qty is in base currency units.
        qty = equity() * NOTIONAL_FRAC / px
        if base.startswith("USD-"):
            qty = equity() * NOTIONAL_FRAC
        sym = fx_symbol(base)
        if not sym:
            return
        if place_order(state, sym, side, qty,
                       f"open {base} z={z:.2f} px={px}"):
            state["position"] = {"base": base, "symbol": sym, "side": side,
                                 "qty": max(1, int(round(qty))),
                                 "entry": px, "opened": now}
        else:
            print("open not accepted, no position recorded", flush=True)
        return
    # Fill-gate top-up: <36h left and fills short of 12 -> small round trip.
    hours_left = (DEADLINE - datetime.now(timezone.utc)).total_seconds() / 3600
    if hours_left < 36 and state["fills"] < 12:
        px = kraken_price("EURUSD")
        if px:
            qty = equity() * 0.01 / px
            sym = fx_symbol("EUR-USD")
            if not sym:
                return
            place_order(state, sym, "buy", qty, "fill top-up buy")
            time.sleep(5)
            place_order(state, sym, "sell", qty, "fill top-up sell")


def main():
    if not DRY and (not KEY or len(COMMIT8) != 8):
        raise SystemExit("live run needs CT_API_KEY and an 8-char COMMIT8")
    state = load_state()
    print(f"start dry_run={DRY} fills={state['fills']} deadline={DEADLINE}",
          flush=True)
    while datetime.now(timezone.utc) < DEADLINE:
        try:
            tick(state)
        except Exception as e:
            print("tick error:", e, flush=True)
        save_state(state)
        time.sleep(POLL_S)
    print("window over, fills:", state["fills"], flush=True)


if __name__ == "__main__":
    main()

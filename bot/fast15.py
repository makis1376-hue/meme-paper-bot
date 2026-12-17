"""Γρήγορο breakout 15 λεπτών (paper, 100$): ΠΕΙΡΑΜΑ ΣΥΧΝΩΝ TRADES, 17/12/2026.

Ερώτημα: μπορεί ένας agent με πολλά γρήγορα trades να βγάλει κάτι ΜΕΤΑ τα κόστη;
Το backtest λέει «μάλλον όχι»: χωρίς κόστη +0,1–0,2%/trade, με κόστη 0,06% ανά πλευρά από −12% έως +19%
(μόνο 60 μέρες δεδομένων, η καλύτερη από 12 παραλλαγές ⇒ πιθανότατα τύχη). Εδώ το ελέγχουμε ζωντανά σε paper.

Κανόνες (BTC, ETH, SOL· κεριά 15′ Coinbase, μόνο ΚΛΕΙΣΜΕΝΑ κεριά):
- Long: κλείσιμο πάνω από το υψηλότερο κλείσιμο των 20 προηγούμενων κεριών ΚΑΙ πάνω από τον μέσο 200 κεριών.
- Short: κλείσιμο κάτω από το χαμηλότερο κλείσιμο των 20 προηγούμενων κεριών ΚΑΙ κάτω από τον μέσο 200 κεριών.
- Έξοδος: πάντα μετά από 12 κεριά (3 ώρες). Χωρίς stop.
- 1 θέση ανά coin, 1/3 του κεφαλαίου η καθεμία. Κόστος 0,06% ανά πλευρά (taker perp + ολίσθηση).
Απόσυρση: ίδιος κανόνας με τους άλλους (≥20 trades και κάτω από 92$).
"""
import time

from . import engine, majors

COINS = ("BTC", "ETH", "SOL")
BAR = 900
LOOK, TREND, HOLD = 20, 200, 12
SLOT = 1 / 3
COST = 0.0006
EPOCH = "2026-12-17-fast15"
_C = {}


def candles(coin):
    """Κλεισμένα κεριά 15′ (time, close), παλιότερο πρώτο. Ανανέωση κάθε 60″."""
    hit = _C.get(coin)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    raw = majors._try(lambda: majors._http(
        f"https://api.exchange.coinbase.com/products/{majors.COINS[coin]['cb']}/candles?granularity={BAR}"))
    if not raw:
        return hit[1] if hit else None
    now = time.time()
    out = [(int(r[0]), float(r[4])) for r in sorted(raw, key=lambda r: r[0]) if int(r[0]) + BAR <= now]
    _C[coin] = (now, out)
    return out


def _value(p, px):
    return p["cost"] + p["side"] * (px - p["entry"]) * p["shares"] - COST * p["shares"] * p["entry"]


def _close(st, p, px, now):
    pnl = p["side"] * (px - p["entry"]) * p["shares"] - COST * p["shares"] * (px + p["entry"])
    st["balance"] += p["cost"] + pnl
    st["positions"].remove(p)
    st["closed"].append({"id": p["id"], "name": p["name"], "side": "long" if p["side"] > 0 else "short",
                         "entry_time": p["entry_time"], "exit_time": engine.iso(now),
                         "hold_min": round((now - engine.parse_time(p["entry_time"])).total_seconds() / 60, 1),
                         "entry_market": p["entry"], "exit_market": px, "pnl": round(pnl, 4),
                         "pnl_pct": round(100 * pnl / p["cost"], 2), "reason": "3 ώρες"})
    engine.log(st, now, f"ΚΛΕΙΣΙΜΟ {p['name']} ({'long' if p['side'] > 0 else 'short'}) — {pnl:+.2f}$")


def cycle(st, now=None, candles_fn=candles):
    now = now or engine.now_utc()
    last = st.setdefault("last_bar", {})
    for coin in COINS:
        b = candles_fn(coin)
        if not b or len(b) < TREND + 1:
            continue
        t, px = b[-1]
        pos = next((p for p in st["positions"] if p["name"] == coin), None)
        if pos:
            pos["value"] = round(_value(pos, px), 4)
            pos["last_pct"] = round(100 * pos["side"] * (px / pos["entry"] - 1), 2)
        if last.get(coin) == t:          # κάθε κερί μετράει μία φορά
            continue
        last[coin] = t
        if pos:
            pos["bars"] = pos.get("bars", 0) + 1
            if pos["bars"] >= HOLD:
                _close(st, pos, px, now)
                pos = None
        if pos:
            continue
        c = [x[1] for x in b]
        prev = c[-LOOK - 1:-1]
        sma = sum(c[-TREND - 1:]) / (TREND + 1)
        side = 1 if px > max(prev) and px > sma else -1 if px < min(prev) and px < sma else 0
        if not side:
            continue
        cost = min(SLOT * majors.equity(st), st["balance"])
        if cost < 1:
            continue
        st["balance"] -= cost
        st["positions"].append({"id": st["next_id"], "name": coin, "side": side, "entry": px, "shares": cost / px,
                                "cost": round(cost, 4), "entry_time": engine.iso(now), "bars": 0,
                                "value": round(cost - COST * cost, 4)})
        st["next_id"] += 1
        engine.log(st, now, f"{'LONG' if side > 0 else 'SHORT'} {coin} {cost:.2f}$ @ {px:.2f}")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)

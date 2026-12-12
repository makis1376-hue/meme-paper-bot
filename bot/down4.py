"""4 πτώσεις στις 5 μέρες σε 13 ETF (Connors «MDD», paper, 100$).

Πηγή: L. Connors, «High Probability ETF Trading» (κανόνας Multiple Days Down)· αίτημα Δημήτρη 12/12 (X @QuantifiedStrat).

Κανόνες (backtest Yahoo, προσαρμοσμένες τιμές, 12/12/2026):
- Κάθε μέρα συναλλαγών 15:40–16:00 Νέα Υόρκη (22:40–23:00 Ελλάδα), με τη σημερινή τιμή ως κλείσιμο:
- Είσοδος (long, χωρίς μόχλευση): κλείσιμο > μέσος 200 ημερών, κλείσιμο < μέσος 5 ημερών και
  τουλάχιστον 4 από τις 5 τελευταίες μέρες πτωτικές. Έως 5 θέσεις × 20%· προτεραιότητα στο ETF
  που είναι πιο κάτω από τον μέσο 5 ημερών.
- Έξοδος: κλείσιμο πάνω από τον μέσο 5 ημερών. Χωρίς stop.
- Κόστος 0,05% ανά πλευρά.
Αποτελέσματα: 2003–2020 PF 1,45 (1.471 trades)· ΕΚΤΟΣ ΔΕΙΓΜΑΤΟΣ 2021–2026 PF 1,70 (558 trades, 69% επιτυχία,
+0,33%/trade, CAGR 6%, χειρότερη πτώση −10,5%)· PF 1,46 με διπλά κόστη, όλα τα έτη 2021–2026 θετικά.
"""
import time
from zoneinfo import ZoneInfo

from . import engine, majors, rsi2

NY = ZoneInfo("America/New_York")
TICKERS = ["SPY", "QQQ", "IWM", "DIA", "XLK", "XLF", "XLE", "XLV", "XLI", "EFA", "EEM", "TLT", "GLD"]
TREND, MA, DOWNS, EXIT_SMA = 200, 5, 4, 5
MAX_POS, SLOT = 5, 0.20
COST = 0.0005
EPOCH = "2026-12-12-down4"
WINDOW = ((15, 40), (16, 0))
MARK_EVERY = 900
_C = {}


def daily(sym):
    """Ημερήσια κλεισίματα 2 ετών (τελευταίο = τρέχουσα τιμή), με cache 2 λεπτών ανά σύμβολο."""
    c = _C.get(sym)
    if c and time.time() - c[0] < 120:
        return c[1]
    rsi2._CACHE.update(t=0.0, data=None)
    d = rsi2.yahoo_daily(sym)
    rsi2._CACHE.update(t=0.0, data=None)          # να μη «μπερδευτεί» ο agent RSI(2) Nasdaq με άλλο σύμβολο
    if d:
        _C[sym] = (time.time(), d)
    return d


def signal(c):
    """True αν το τελευταίο κλείσιμο δίνει σήμα εισόδου. c = λίστα κλεισιμάτων (≥ TREND+1)."""
    if len(c) < TREND + 1:
        return False
    downs = sum(1 for a, b in zip(c[-6:-1], c[-5:]) if b < a)
    return c[-1] > sum(c[-TREND:]) / TREND and c[-1] < sum(c[-MA:]) / MA and downs >= DOWNS


def _close(st, p, price, reason, now):
    gross = (price - p["entry"]) * p["shares"]
    pnl = gross - COST * p["shares"] * (price + p["entry"])
    st["balance"] += p["cost"] + pnl
    st["positions"].remove(p)
    st["closed"].append({"id": p["id"], "name": p["name"], "entry_time": p["entry_time"], "exit_time": engine.iso(now),
                         "hold_min": round((now - engine.parse_time(p["entry_time"])).total_seconds() / 60, 1),
                         "entry_market": p["entry"], "exit_market": price, "pnl": round(pnl, 4),
                         "pnl_pct": round(100 * pnl / p["cost"], 2), "reason": reason})
    engine.log(st, now, f"ΠΩΛΗΣΗ {p['name']} — {reason} — {pnl:+.2f}$")


def cycle(st, now=None, daily_fn=daily):
    now = now or engine.now_utc()
    ny = now.astimezone(NY)
    today = ny.date().isoformat()
    in_window = ny.weekday() < 5 and WINDOW[0] <= (ny.hour, ny.minute) < WINDOW[1]
    now_s = int(now.timestamp())
    if st["positions"] and (in_window or now_s - st.get("last_mark", 0) >= MARK_EVERY):
        st["last_mark"] = now_s
        for p in st["positions"]:
            b = daily_fn(p["name"])
            if b:
                px = b[-1][1]
                p["value"] = round(p["cost"] + (px - p["entry"]) * p["shares"] - COST * p["shares"] * p["entry"], 4)
                p["last_pct"] = round(100 * (px / p["entry"] - 1), 2)
    if not in_window or st.get("day") == today:
        st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
        majors.snap(st, now)
        return
    data = {}
    for t in TICKERS:
        b = daily_fn(t)
        if b and len(b) >= TREND + 5 and b[-1][0] == today:
            data[t] = [x[1] for x in b]
    if len(data) < len(TICKERS) // 2:
        if ny.hour == 15 and ny.minute >= 55:
            raise RuntimeError("λίγες τιμές ETF από το Yahoo για τον agent «4 πτώσεις στις 5»")
        majors.snap(st, now)
        return
    st["day"] = today
    for p in list(st["positions"]):
        c = data.get(p["name"])
        if not c:
            continue
        p["days"] = p.get("days", 0) + 1
        if c[-1] > sum(c[-EXIT_SMA:]) / EXIT_SMA:
            _close(st, p, c[-1], "πάνω από τον μέσο 5 ημερών", now)
    held = {p["name"] for p in st["positions"]}
    cands = []
    for t, c in data.items():
        if t not in held and signal(c):
            cands.append((c[-1] / (sum(c[-MA:]) / MA) - 1, t, c[-1]))
    eq = majors.equity(st)
    for dist, t, px in sorted(cands)[:max(0, MAX_POS - len(st["positions"]))]:
        cost = min(SLOT * eq, st["balance"])
        if cost < 1:
            break
        sh = cost / px
        st["balance"] -= cost
        st["positions"].append({"id": st["next_id"], "name": t, "entry": px, "shares": sh, "cost": round(cost, 4),
                                "entry_time": engine.iso(now), "days": 0, "value": round(cost, 4),
                                "below_sma5_pct": round(100 * dist, 2)})
        st["next_id"] += 1
        engine.log(st, now, f"ΑΓΟΡΑ {t} {cost:.2f}$ @ {px:.2f} ({100 * dist:+.1f}% από τον μέσο 5 ημερών)")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)

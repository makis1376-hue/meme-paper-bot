"""RSI(2) με μόχλευση 3x (paper, 100$): ΠΕΙΡΑΜΑ ΥΨΗΛΟΥ ΡΙΣΚΟΥ, 17/12/2026.

Ίδια λογική με το RSI(2) του Connors, αλλά το σήμα βγαίνει από τον «κανονικό» δείκτη και η αγορά γίνεται
στο ETF με 3x μόχλευση: QQQ→TQQQ, SOXX→SOXL, SPY→UPRO.

Κανόνες (αποφασίστηκαν ΠΡΙΝ από το backtest, όχι διαλεγμένοι εκ των υστέρων):
- Κάθε μέρα συναλλαγών 15:40–16:00 Νέα Υόρκη, με τη σημερινή τιμή ως κλείσιμο.
- Είσοδος: RSI(2) του δείκτη < 10 ΚΑΙ δείκτης πάνω από τον μέσο 200 ημερών → αγορά του 3x ETF.
  Έως 2 θέσεις, 50% του κεφαλαίου η καθεμία· προτεραιότητα στο χαμηλότερο RSI.
- Έξοδος: ο δείκτης κλείνει πάνω από τον μέσο 5 ημερών, ή μετά από 10 μέρες. Χωρίς stop.
- Κόστος 0,03% ανά πλευρά.
Backtest (Yahoo, προσαρμοσμένες τιμές, 17/12/2026):
- 2011–2020: 210 trades (~19/χρόνο), 65% επιτυχία, PF 1,46, +7%/χρόνο, ΧΕΙΡΟΤΕΡΗ ΠΤΩΣΗ −45%.
- ΕΚΤΟΣ ΔΕΙΓΜΑΤΟΣ 2021–2026: 130 trades, 70% επιτυχία, PF 2,48, +24%/χρόνο, χειρότερη πτώση −24%.
- Χειρότερο μεμονωμένο trade: −25% (TQQQ) / −28% (SOXL).
Αργό: ~2 trades τον μήνα, άρα ~10 μήνες για 20 trades.
"""
from zoneinfo import ZoneInfo

from . import engine, majors, rsi2, rsi2etf

NY = ZoneInfo("America/New_York")
PAIRS = {"QQQ": "TQQQ", "SOXX": "SOXL", "SPY": "UPRO"}   # δείκτης → 3x ETF
RSI_IN, TREND, EXIT_SMA, MAX_DAYS = 10.0, 200, 5, 10
MAX_POS, SLOT = 2, 0.50
COST = 0.0003
EPOCH = "2026-12-17-lev3"
WINDOW = ((15, 40), (16, 0))
MARK_EVERY = 900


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


def _today(b, today):
    return b and len(b) >= TREND + 5 and b[-1][0] == today


def cycle(st, now=None, daily_fn=rsi2etf.daily):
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
    und, lev = {}, {}
    for u, l in PAIRS.items():
        bu, bl = daily_fn(u), daily_fn(l)
        if _today(bu, today) and bl and bl[-1][0] == today:
            und[u] = [x[1] for x in bu]
            lev[l] = bl[-1][1]
    if len(und) < len(PAIRS):
        if ny.hour == 15 and ny.minute >= 55 and not und:
            raise RuntimeError("καθόλου τιμές για τον agent 3x από το Yahoo")
        if not (ny.hour == 15 and ny.minute >= 55):
            majors.snap(st, now)
            return
    st["day"] = today
    # έξοδοι (το σήμα εξόδου βγαίνει από τον δείκτη)
    for p in list(st["positions"]):
        c, px = und.get(p["under"]), lev.get(p["name"])
        if not c or px is None:
            continue
        p["days"] = p.get("days", 0) + 1
        if c[-1] > sum(c[-EXIT_SMA:]) / EXIT_SMA:
            _close(st, p, px, f"{p['under']} πάνω από τον μέσο 5 ημερών", now)
        elif p["days"] >= MAX_DAYS:
            _close(st, p, px, f"{MAX_DAYS} μέρες", now)
    # είσοδοι
    held = {p["name"] for p in st["positions"]}
    cands = []
    for u, c in und.items():
        l = PAIRS[u]
        if l in held or l not in lev:
            continue
        r = rsi2.rsi(c[-60:])
        if r is not None and r < RSI_IN and c[-1] > sum(c[-TREND:]) / TREND:
            cands.append((r, u, l, lev[l]))
    eq = majors.equity(st)
    for r, u, l, px in sorted(cands)[:max(0, MAX_POS - len(st["positions"]))]:
        cost = min(SLOT * eq, st["balance"])
        if cost < 1:
            break
        st["balance"] -= cost
        st["positions"].append({"id": st["next_id"], "name": l, "under": u, "entry": px, "shares": cost / px,
                                "cost": round(cost, 4), "entry_time": engine.iso(now), "days": 0,
                                "value": round(cost, 4), "rsi": round(r, 1)})
        st["next_id"] += 1
        engine.log(st, now, f"ΑΓΟΡΑ {l} {cost:.2f}$ @ {px:.2f} (RSI2 {u} {r:.1f})")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)

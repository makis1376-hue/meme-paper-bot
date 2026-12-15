"""IBS 5 ημερών σε QQQ και SPY (paper, 100$): αγορά όταν η τιμή κλείνει στο κάτω άκρο του εύρους 5 ημερών.

Πηγή: αίτημα Δημήτρη 12/12 (X @QuantifiedStrat, «IBS 5 ημερών»)· Pagonidis, «The IBS Effect» (NAAIM 2014).

IBS5 = (κλείσιμο − χαμηλότερο χαμηλό 5 ημερών) / (υψηλότερο υψηλό 5 ημερών − χαμηλότερο χαμηλό 5 ημερών).

Κανόνες (ίδιοι με το backtest του ερευνητή, Yahoo ημερήσια προσαρμοσμένα, 15/12/2026):
- Κάθε μέρα συναλλαγών 15:40–16:00 Νέα Υόρκη (22:40–23:00 Ελλάδα), με τη σημερινή τιμή ως κλείσιμο
  και το σημερινό υψηλό/χαμηλό μέχρι εκείνη τη στιγμή.
- Είσοδος (long, χωρίς μόχλευση, 50% του κεφαλαίου ανά ETF): κλείσιμο > μέσος 200 ημερών ΚΑΙ IBS5 < 0,15.
- Έξοδος: κλείσιμο πάνω από το χθεσινό υψηλό. Χωρίς stop, χωρίς όριο ημερών.
- Κόστος 0,05% ανά πλευρά.
Αποτελέσματα (QQQ+SPY μαζί): 2003–2017 PF 1,87 (320 trades)· ΕΚΤΟΣ ΔΕΙΓΜΑΤΟΣ 2018–2026 PF 2,05,
203 trades, 77% επιτυχία, CAGR 6,1%, χειρότερη πτώση −10,9%, Sharpe 0,77. 18 γειτονικές ρυθμίσεις
(SMA100/200, όριο 0,10/0,15/0,20, εκτέλεση στο κλείσιμο ή στο επόμενο άνοιγμα) OOS PF 1,52–2,55.
"""
import json
import time
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import engine, majors

NY = ZoneInfo("America/New_York")
TICKERS = ["QQQ", "SPY"]
TREND, N, IBS_IN = 200, 5, 0.15
SLOT = 0.5
COST = 0.0005
EPOCH = "2026-12-15-ibs5"
WINDOW = ((15, 40), (16, 0))
MARK_EVERY = 900
_C = {}


def daily(sym):
    """Ημερήσια κεριά 2 ετών: λίστα (ημερομηνία ΝΥ, υψηλό, χαμηλό, κλείσιμο)· το τελευταίο = σημερινό/τρέχον."""
    c = _C.get(sym)
    if c and time.time() - c[0] < 120:
        return c[1]
    for host in ("query1", "query2"):
        try:
            req = urllib.request.Request(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=2y",
                headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode())
            res = d["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            out = []
            for t, h, lo, cl in zip(res.get("timestamp") or [], q["high"], q["low"], q["close"]):
                if None in (h, lo, cl):
                    continue
                day = datetime.fromtimestamp(t, timezone.utc).astimezone(NY).date().isoformat()
                row = (day, float(h), float(lo), float(cl))
                if out and out[-1][0] == day:
                    out[-1] = row
                else:
                    out.append(row)
            meta = res.get("meta", {})
            px = meta.get("regularMarketPrice")
            if out and px:
                day, h, lo, _ = out[-1]
                px = float(px)
                h = max(h, float(meta.get("regularMarketDayHigh") or h), px)
                lo = min(lo, float(meta.get("regularMarketDayLow") or lo), px)
                out[-1] = (day, h, lo, px)
            if out:
                _C[sym] = (time.time(), out)
                return out
        except Exception:
            time.sleep(2)
    return None


def ibs5(bars):
    """IBS 5 ημερών του τελευταίου κεριού."""
    w = bars[-N:]
    hi, lo = max(b[1] for b in w), min(b[2] for b in w)
    if hi <= lo:
        return 0.5
    return (bars[-1][3] - lo) / (hi - lo)


def signal(bars):
    """True αν το τελευταίο κερί δίνει είσοδο (κλείσιμο > SMA200 και IBS5 < 0,15)."""
    if len(bars) < TREND + 1:
        return False
    c = [b[3] for b in bars]
    return c[-1] > sum(c[-TREND:]) / TREND and ibs5(bars) < IBS_IN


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
                px = b[-1][3]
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
            data[t] = b
    if len(data) < len(TICKERS):
        if ny.hour == 15 and ny.minute >= 55:
            raise RuntimeError("δεν ήρθαν σημερινές τιμές QQQ/SPY από το Yahoo για τον agent «IBS 5 ημερών»")
        majors.snap(st, now)
        return
    st["day"] = today
    for p in list(st["positions"]):
        b = data[p["name"]]
        p["days"] = p.get("days", 0) + 1
        if b[-1][3] > b[-2][1]:
            _close(st, p, b[-1][3], f"κλείσιμο {b[-1][3]:.2f} πάνω από το χθεσινό υψηλό {b[-2][1]:.2f}", now)
    held = {p["name"] for p in st["positions"]}
    eq = majors.equity(st)
    for t, b in data.items():
        x = round(ibs5(b), 3)
        if t in held:
            continue
        if not signal(b):
            engine.log(st, now, f"{today}: {t} IBS5 {x:.2f}, τιμή {b[-1][3]:.2f} — καμία θέση")
            continue
        cost = min(SLOT * eq, st["balance"])
        if cost < 1:
            break
        px = b[-1][3]
        sh = cost / px
        st["balance"] -= cost
        st["positions"].append({"id": st["next_id"], "name": t, "entry": px, "shares": sh, "cost": round(cost, 4),
                                "entry_time": engine.iso(now), "days": 0, "value": round(cost - COST * sh * px, 4),
                                "ibs5": x})
        st["next_id"] += 1
        engine.log(st, now, f"ΑΓΟΡΑ {t} {cost:.2f}$ @ {px:.2f} (IBS5 {x:.2f}, πάνω από τον μέσο 200 ημερών)")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)

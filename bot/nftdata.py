"""NFT δεδομένα (κρυφός agent, ΧΩΡΙΣ trades): ξεκίνημα 18/12/2026.

Σκοπός: να χτίσουμε ΔΙΚΟ μας ιστορικό, γιατί τα API δεν δίνουν ιστορικό floor και ο όγκος NFT έχει πολύ wash trading.
Κάθε 6 ώρες καταγράφει για 5 collections: floor (ETH και USD), όγκο 24ώρου, αριθμό πωλήσεων 24ώρου,
και τις τιμές των NFT-συνδεδεμένων tokens (PENGU, APE). Πηγή: CoinGecko δωρεάν API, χωρίς κλειδί.
Δεν αγοράζει τίποτα: balance μένει 100$. Κρυφός (HIDDEN), δεν μετράει στο ταμπλό.
Αν η πηγή αποτύχει, δεν γράφει τίποτα και ξαναδοκιμάζει στον επόμενο γύρο.
"""
from . import engine, majors

COLLECTIONS = ("cryptopunks", "bored-ape-yacht-club", "pudgy-penguins", "azuki", "milady-maker")
TOKENS = ("pudgy-penguins", "apecoin")        # PENGU, APE (ids του CoinGecko)
EVERY = 6 * 3600
KEEP = 400                                    # ~100 μέρες
EPOCH = "2026-12-18-nftdata"
API = "https://api.coingecko.com/api/v3"


def fetch_collection(cid):
    d = majors._try(lambda: majors._http(f"{API}/nfts/{cid}"))
    if not d:
        return None
    fp = d.get("floor_price") or {}
    vol = d.get("volume_24h") or {}
    return {"id": cid, "floor_eth": fp.get("native_currency"), "floor_usd": fp.get("usd"),
            "vol_usd": vol.get("usd"), "sales_24h": d.get("one_day_sales"),
            "holders": d.get("number_of_unique_addresses")}


def fetch_tokens():
    d = majors._try(lambda: majors._http(f"{API}/simple/price?ids={','.join(TOKENS)}&vs_currencies=usd"))
    return {k: v.get("usd") for k, v in (d or {}).items()} or None


def cycle(st, now=None, coll_fn=fetch_collection, tok_fn=fetch_tokens):
    now = now or engine.now_utc()
    data = st.setdefault("data", [])
    if data and (now - engine.parse_time(data[-1]["t"])).total_seconds() < EVERY:
        majors.snap(st, now)
        return
    rows = [r for r in (coll_fn(c) for c in COLLECTIONS) if r]
    toks = tok_fn()
    if rows or toks:
        data.append({"t": engine.iso(now), "c": rows, "tok": toks or {}})
        st["data"] = data[-KEEP:]
        engine.log(st, now, f"Καταγραφή: {len(rows)}/{len(COLLECTIONS)} collections")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)

"""
Refreshes docs/data/listings.json.

 - Amazon rows come from config/amazon_products.csv (live price from Amazon's Creators API).
 - Other stores come from config/manual_listings.csv (prices you type in).

Keys come from environment variables (GitHub "secrets"): CLIENT_ID, CLIENT_SECRET, PARTNER_TAG.
If anything goes wrong the old listings.json is left untouched and this script exits with an error.
"""
import csv, json, os, re, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN_URL = os.environ.get("CREATORS_TOKEN_URL", "https://api.amazon.co.uk/auth/o2/token")
API_URL = os.environ.get("CREATORS_API_URL", "https://creatorsapi.amazon/catalog/v1/getItems")
MARKET = "www.amazon.in"
IST = timezone(timedelta(hours=5, minutes=30))
TYPES = {"coin", "bar", "coinpendant", "pendant", "vedhani"}
STORES = {"Amazon", "Flipkart", "Myntra", "AJIO", "Shopsy"}


def now_iso():
    return datetime.now(IST).isoformat(timespec="seconds")


def post_json(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def parse_title(title):
    t = title or ""
    low = t.lower()
    purity = ""
    m = re.search(r'\b(999|995|916|750)\b', t)
    if m:
        purity = m.group(1)
    else:
        k = re.search(r'\b(24|22|18)\s*(?:kt|k|karat|carat)\b', low)
        if k:
            purity = {"24": "999", "22": "916", "18": "750"}[k.group(1)]
    w = re.search(r'(\d+(?:\.\d+)?)\s*(?:gm|gms|gram|grams|g)\b', low)
    weight = w.group(1) if w else ""
    if re.search(r'coin[^|]*pendant|pendant[^|]*coin', low): kind = "coinpendant"
    elif "vedhani" in low: kind = "vedhani"
    elif "pendant" in low: kind = "pendant"
    elif "coin" in low: kind = "coin"
    elif re.search(r'\bbar\b|biscuit', low): kind = "bar"
    else: kind = ""
    return weight, purity, kind


def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = []
        for r in csv.DictReader(f):
            if any((v or "").strip() for v in r.values()) and not (r.get(next(iter(r))) or "").strip().startswith("#"):
                rows.append({k.strip(): (v or "").strip() for k, v in r.items() if k})
        return rows


def to_num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except Exception:
        return None


def amazon_items(tag):
    cid, secret = os.environ.get("CLIENT_ID", ""), os.environ.get("CLIENT_SECRET", "")
    if not cid or not secret:
        print("ERROR: CLIENT_ID / CLIENT_SECRET are not set."); sys.exit(1)
    rows = read_csv(ROOT / "config" / "amazon_products.csv")
    asins = []
    for r in rows:
        a = re.sub(r'[^A-Z0-9]', '', r.get("asin", "").upper())
        if len(a) == 10 and a not in asins:
            asins.append(a)
    if not asins:
        return []
    st, tx = post_json(TOKEN_URL, {"grant_type": "client_credentials", "client_id": cid, "client_secret": secret,
                                   "scope": "creatorsapi::default"}, {"Content-Type": "application/json"})
    if st != 200:
        print(f"ERROR: sign-in to Amazon failed (HTTP {st}): {tx[:300]}"); sys.exit(1)
    token = json.loads(tx)["access_token"]

    api = {}
    for i in range(0, len(asins), 10):
        batch = asins[i:i + 10]
        st, tx = post_json(API_URL, {"itemIds": batch, "itemIdType": "ASIN", "marketplace": MARKET, "partnerTag": tag,
            "resources": ["itemInfo.title", "offersV2.listings.price", "offersV2.listings.availability",
                          "offersV2.listings.merchantInfo"]},
            {"Authorization": "Bearer " + token, "Content-Type": "application/json", "x-marketplace": MARKET})
        if st != 200:
            print(f"ERROR: Amazon batch failed (HTTP {st}): {tx[:300]}"); sys.exit(1)
        for it in (json.loads(tx).get("itemsResult") or {}).get("items", []):
            api[it.get("asin")] = it
        if i + 10 < len(asins):
            time.sleep(1.2)

    out, stamp = [], now_iso()
    for r in rows:
        a = re.sub(r'[^A-Z0-9]', '', r.get("asin", "").upper())
        it = api.get(a)
        if not it:
            print(f"SKIPPED {a}: Amazon returned nothing for it."); continue
        title = ((it.get("itemInfo") or {}).get("title") or {}).get("displayValue", "")
        lst = (it.get("offersV2") or {}).get("listings") or []
        lst = [l for l in lst if l.get("isBuyBoxWinner")] or lst
        if not lst:
            print(f"SKIPPED {a}: no price available right now."); continue
        l = lst[0]
        price = to_num((((l.get("price") or {}).get("money")) or {}).get("amount"))
        if not price:
            print(f"SKIPPED {a}: no price available right now."); continue
        pw, pp, pk = parse_title(title)
        weight = to_num(r.get("weight_g")) or to_num(pw)
        purity = int(to_num(r.get("purity")) or to_num(pp) or 0)
        kind = r.get("type") or pk
        if not weight or purity not in (999, 995, 916) or kind not in TYPES:
            print(f"SKIPPED {a}: needs weight_g, purity and type filled in config/amazon_products.csv (title: {title[:60]})"); continue
        seller = r.get("seller") or (l.get("merchantInfo") or {}).get("name", "")
        avail = (l.get("availability") or {}).get("type", "")
        out.append({"id": "amazon-" + a, "store": "Amazon", "asin": a,
                    "name": r.get("name") or title[:70], "type": kind, "weight_g": weight, "purity": purity,
                    "price": price, "seller": seller, "in_stock": avail == "IN_STOCK", "availability": avail,
                    "url": f"https://www.amazon.in/dp/{a}?tag={tag}", "offer": None, "checked_at": stamp})
    return out


def manual_items():
    out = []
    for n, r in enumerate(read_csv(ROOT / "config" / "manual_listings.csv"), 2):
        why = None
        price, weight = to_num(r.get("price_inr")), to_num(r.get("weight_g"))
        purity = to_num(r.get("purity"))
        if r.get("store") not in STORES or r.get("store") == "Amazon": why = "store must be Flipkart, Myntra, AJIO or Shopsy"
        elif r.get("type") not in TYPES: why = "type must be one of " + ", ".join(sorted(TYPES))
        elif not price or not weight or purity not in (999, 995, 916): why = "price_inr, weight_g and purity (999/995/916) are required"
        elif not r.get("url", "").startswith("https://"): why = "url must be your affiliate link starting with https://"
        elif not re.fullmatch(r'\d{4}-\d{2}-\d{2}', r.get("checked_on", "")): why = "checked_on must look like 2026-12-16"
        if why:
            print(f"SKIPPED manual row {n}: {why}"); continue
        amt = to_num(r.get("offer_amount_inr")) or 0
        offer = {"text": r.get("offer_text") or "Offer", "amount": amt} if amt > 0 else None
        out.append({"id": f"{r['store'].lower()}-{n}", "store": r["store"], "name": r.get("name") or "Gold listing",
                    "type": r["type"], "weight_g": weight, "purity": int(purity), "price": price,
                    "seller": r.get("seller", ""), "in_stock": True, "availability": "IN_STOCK", "url": r["url"],
                    "offer": offer, "checked_at": r["checked_on"] + "T00:00:00+05:30"})
    return out


def main():
    tag = os.environ.get("PARTNER_TAG") or "webappgold-21"
    items = amazon_items(tag) + manual_items()
    if not items:
        print("ERROR: no listings were produced, so the old file is kept."); sys.exit(1)
    dest = ROOT / "docs" / "data" / "listings.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({"generated_at": now_iso(), "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK: wrote {len(items)} listings.")


if __name__ == "__main__":
    main()

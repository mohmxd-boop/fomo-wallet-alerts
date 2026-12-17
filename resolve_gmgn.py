#!/usr/bin/env python3
"""One-shot: resolve GMGN top-wallet addresses to FOMO handles/userIds.

Run manually via the "Resolve GMGN wallets" workflow. Results are written to
gmgn_fomo_handles.csv, which fomo_watch.py reads to watch those traders and to
badge them in alerts. Costs ~250 credits per miss and ~2,500 per hit.
"""
import os, csv, json, time, urllib.request, urllib.error, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
API = "https://api.fomoapi.io"
KEY = os.environ.get("FOMO_API_KEY", "").strip()

SRC = os.path.join(BASE, "gmgn_smart_wallets.csv")
OUT = os.path.join(BASE, "gmgn_fomo_handles.csv")


def owner(address):
    """Resolve with a short pause and a retry on rate limiting (429)."""
    url = f"{API}/v2/wallets/owner/{urllib.parse.quote(address)}"
    headers = {
        "authorization": f"Bearer {KEY}",
        "User-Agent": "fomo-watch/1.0",
        "Accept": "application/json",
    }
    for attempt in range(4):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8", "ignore")), r.headers.get("x-credits-remaining")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:160]
            if e.code == 429 and attempt < 3:
                time.sleep(2 * (attempt + 1))
                continue
            print(f"  HTTP {e.code}: {body}")
            return {"_error": e.code}, None
        except Exception as e:
            print(f"  error: {e}")
            return {"_error": str(e)[:80]}, None
    return {"_error": 429}, None


def main():
    if not KEY:
        raise SystemExit("Missing FOMO_API_KEY")
    rows = list(csv.DictReader(open(SRC, newline="", encoding="utf-8-sig")))
    out = []
    hits = 0
    for i, r in enumerate(rows, 1):
        addr = (r.get("address") or "").strip()
        if not addr:
            continue
        data, rem = owner(addr)
        found = bool(data.get("found"))
        handle = (data.get("handle") or "").strip() if found else ""
        uid = (data.get("userId") or "").strip() if found else ""
        if found:
            hits += 1
        out.append({
            "rank": r.get("rank", ""),
            "chain": r.get("chain", ""),
            "gmgn_address": addr,
            "label": r.get("label", ""),
            "found": "true" if found else "false",
            "handle": handle.lower(),
            "userId": uid,
        })
        print(f"[{i}/{len(rows)}] {r.get('label','')} {addr[:8]} -> {handle or 'miss'}"
              + (f" (credits {rem})" if rem else ""))
        time.sleep(0.4)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["rank", "chain", "gmgn_address", "label",
                                          "found", "handle", "userId"])
        w.writeheader()
        w.writerows(out)
    print(f"done: {hits}/{len(out)} resolved -> {OUT}")


if __name__ == "__main__":
    main()

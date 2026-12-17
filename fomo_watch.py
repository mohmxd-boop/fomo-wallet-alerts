#!/usr/bin/env python3
"""One-shot FOMO watcher for GitHub Actions.

Detects when >=2 of the watched wallets BUY the same token within WINDOW_MINUTES
and sends a Telegram message. Keeps its checkpoint in state.json (committed back
to the repo by the workflow). No third-party packages needed.
"""
import os, json, csv, html, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE, "state.json")
WALLETS_CSV = os.path.join(BASE, "fomo_top100_wallets.csv")

API = "https://api.fomoapi.io"
FOMO_KEY = os.environ.get("FOMO_API_KEY", "").strip()
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

MIN_WALLETS = int(os.environ.get("MIN_WALLETS", "2"))
WINDOW_MINUTES = int(os.environ.get("WINDOW_MINUTES", "30"))
SEED_MINUTES = int(os.environ.get("SEED_MINUTES", "180"))

CHAIN_ALIASES = {
    "sol": "solana", "eth": "ethereum", "bsc": "bnb", "binance": "bnb",
    "hype": "hyperliquid", "hyperevm": "hyperliquid", "arb": "arbitrum",
    "avax": "avalanche", "robin": "robinhood",
}
FOMO_CHAINS = {
    "solana": "solana", "base": "base", "bnb": "bnb", "ethereum": "ethereum",
    "monad": "monad", "hyperliquid": "hyperliquid", "robinhood": "robinhood",
    "arc": "arc", "elysium": "elysium",
}
GMGN_CHAINS = {
    "solana": "sol", "ethereum": "eth", "base": "base", "bnb": "bsc",
    "arbitrum": "arb", "polygon": "polygon", "avalanche": "avax",
    "monad": "monad", "hyperliquid": "hyperevm",
}
AXIOM_CHAINS = {
    "solana": "sol", "ethereum": "eth", "base": "base", "bnb": "bnb",
    "hyperliquid": "hype", "robinhood": "robinhood", "elysium": "ely",
    "arc": "arc", "ink": "ink",
}


def norm_chain(chain):
    c = (chain or "").strip().lower()
    return CHAIN_ALIASES.get(c, c)


def token_links(chain, address):
    """Return [(label, url)] for GMGN, FOMO and Axiom token pages."""
    c = norm_chain(chain)
    addr = (address or "").strip()
    if not addr or addr == "-":
        return []
    out = []
    g = GMGN_CHAINS.get(c, c)
    if g:
        out.append(("GMGN", f"https://gmgn.ai/{g}/token/{addr}"))
    f = FOMO_CHAINS.get(c, c)
    if f:
        out.append(("FOMO", f"https://fomo.family/tokens/{f}/{addr}"))
    a = AXIOM_CHAINS.get(c)
    if a:
        suffix = "" if a == "sol" else f"?chain={a}"
        out.append(("Axiom", f"https://axiom.trade/meme/{addr}{suffix}"))
    return out


def build_alert(handles, sample, current):
    key_addr = sample.get("address") or "-"
    sym = str(sample.get("symbol") or key_addr)
    chain = str(sample.get("chain") or "?")
    links = token_links(chain, key_addr)
    lines = [
        "🚨 <b>تنبيه شراء FOMO</b>",
        f"العملة: <b>{html.escape(sym)}</b>",
        f"الشبكة: {html.escape(chain)}",
        f"العنوان: <code>{html.escape(str(key_addr))}</code>",
        f"المحافظ ({len(handles)}): " + ", ".join("@" + html.escape(h) for h in handles),
    ]
    if links:
        lines.append("روابط: " + " · ".join(
            f'<a href="{html.escape(u, quote=True)}">{lbl}</a>' for lbl, u in links))
    lines.append(f"النافذة: آخر {WINDOW_MINUTES} دقيقة")
    lines.append(f"UTC: {current.strftime('%Y-%m-%d %H:%M')}")
    rows = []
    if key_addr and key_addr != "-":
        rows.append([{"text": "📋 نسخ عنوان العقد", "copy_text": {"text": str(key_addr)}}])
    if links:
        rows.append([{"text": lbl, "url": u} for lbl, u in links])
    return "\n".join(lines), ({"inline_keyboard": rows} if rows else None)


def now():
    return datetime.now(timezone.utc)


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            return json.load(open(STATE_FILE, encoding="utf-8"))
        except Exception:
            pass
    return {"cursor": None, "recent": {}, "alerted": [], "seen": []}


def save_state(st):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


def load_watched():
    out = set()
    with open(WALLETS_CSV, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            h = (row.get("handle") or "").strip().lower()
            if h:
                out.add(h)
    return out


def fetch(st):
    params = {"type": "buy", "limit": "200"}
    if st.get("cursor"):
        params["cursor"] = st["cursor"]
    else:
        params["since"] = (now() - timedelta(minutes=SEED_MINUTES)).isoformat().replace("+00:00", "Z")
    url = f"{API}/v2/alerts?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"authorization": f"Bearer {FOMO_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.load(r), r.headers.get("x-credits-remaining")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")[:200]
        if e.code in (401, 402):
            raise SystemExit(f"FOMO API error {e.code}: {body}")
        print(f"fetch failed HTTP {e.code}: {body}")
    except Exception as e:
        print(f"fetch failed: {e}")
    return None, None


DRY_RUN = os.environ.get("DRY_RUN", "0").strip() == "1"


def tg_send(text, reply_markup=None):
    if DRY_RUN:
        print("[DRY_RUN] would send:", text)
        if reply_markup:
            print("[DRY_RUN] buttons:", json.dumps(reply_markup, ensure_ascii=False))
        return True
    payload = {
        "chat_id": TG_CHAT, "text": text, "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        data=body, headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        res = json.load(r)
        if not res.get("ok"):
            print("Telegram send failed:", res)
        return res.get("ok")


def main():
    for name, val in (("FOMO_API_KEY", FOMO_KEY), ("TELEGRAM_BOT_TOKEN", TG_TOKEN), ("TELEGRAM_CHAT_ID", TG_CHAT)):
        if not val:
            raise SystemExit(f"Missing GitHub secret: {name}")

    watched = load_watched()
    st = load_state()
    data, remaining = fetch(st)
    if data is None:
        print("Nothing to do; will retry next run.")
        return

    alerts = data.get("alerts") or []
    seen = set(st.get("seen", []))
    recent = st.get("recent", {})
    alerted = set(st.get("alerted", []))
    current = now()
    added = 0

    for a in alerts:
        if (a.get("type") or "").lower() != "buy":
            continue
        handle = (a.get("trader") or a.get("handle") or "").strip().lower()
        if handle not in watched:
            continue
        eid = str(a.get("eventId") or a.get("id") or "")
        if eid and eid in seen:
            continue
        if eid:
            seen.add(eid)

        ts = a.get("ts") or a.get("execTs") or a.get("timestamp")
        if isinstance(ts, (int, float)):
            ts = datetime.fromtimestamp(ts / 1000 if ts > 10_000_000_000 else ts, tz=timezone.utc)
        elif isinstance(ts, str):
            try:
                ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            except Exception:
                ts = current
        else:
            ts = current

        addr = (a.get("tokenAddress") or a.get("address") or "").strip()
        sym = (a.get("token") or a.get("symbol") or "").strip().upper()
        chain = str(a.get("chain") or a.get("chainId") or "?").strip().lower()
        key = f"{chain}:{addr.lower()}" if addr else f"sym:{sym}"
        recent.setdefault(key, []).append({
            "ts": ts.isoformat(), "handle": handle, "symbol": sym,
            "address": addr or "-", "chain": chain,
        })
        added += 1

    print(f"new watched buys: {added}; credits left: {remaining}")

    # prune old events (keep 2x window so pairs across two runs are still caught)
    cutoff = current - timedelta(minutes=WINDOW_MINUTES * 2)
    for key in list(recent):
        kept = []
        for ev in recent[key]:
            try:
                t = datetime.fromisoformat(ev["ts"])
            except Exception:
                continue
            if t >= cutoff:
                kept.append(ev)
        if kept:
            recent[key] = kept
        else:
            recent.pop(key, None)

    # detect groups within the window
    win_cut = current - timedelta(minutes=WINDOW_MINUTES)
    for key, events in sorted(recent.items()):
        in_win = []
        for ev in events:
            try:
                t = datetime.fromisoformat(ev["ts"])
            except Exception:
                continue
            if t >= win_cut:
                in_win.append(ev)
        handles = sorted({ev["handle"] for ev in in_win})
        if len(handles) < MIN_WALLETS:
            continue
        fp = key + "|" + ",".join(handles)
        if fp in alerted:
            continue
        alerted.add(fp)
        sample = in_win[-1]
        msg, markup = build_alert(handles, sample, current)
        print(msg)
        tg_send(msg, markup)

    st["cursor"] = data.get("nextCursor") or st.get("cursor")
    st["recent"] = recent
    st["alerted"] = list(alerted)[-3000:]
    st["seen"] = list(seen)[-3000:]
    st["last_run_utc"] = current.isoformat()
    save_state(st)


if __name__ == "__main__":
    main()

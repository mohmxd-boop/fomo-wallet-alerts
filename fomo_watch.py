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
GMGN_CSV = os.path.join(BASE, "gmgn_fomo_handles.csv")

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
DEX_CHAINS = {
    "solana": "solana", "ethereum": "ethereum", "base": "base", "bnb": "bsc",
    "arbitrum": "arbitrum", "polygon": "polygon", "avalanche": "avalanche",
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


def _http_json(url, headers=None, timeout=25):
    try:
        req = urllib.request.Request(url, headers=headers or {"User-Agent": "fomo-watch/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "ignore")), r.headers.get("x-credits-remaining")
    except urllib.error.HTTPError as e:
        print(f"info fetch HTTP {e.code}: {url.split('?')[0]}")
    except Exception as e:
        print(f"info fetch failed ({url.split('?')[0]}): {e}")
    return None, None


def fetch_token_info(chain, address):
    """Market cap + 24h volume (DexScreener) and holders (FOMO stats, 250 credits)."""
    info = {"holders": None, "market_cap": None, "volume_24h": None, "price_usd": None, "fomo_vol24": None}
    if not address or address == "-":
        return info
    # FOMO token stats -> holders (and 24h flow volume as fallback)
    data, _ = _http_json(
        f"{API}/v2/token/{urllib.parse.quote(address)}/stats",
        {"authorization": f"Bearer {FOMO_KEY}", "User-Agent": "fomo-watch/1.0"},
    )
    if isinstance(data, dict):
        if data.get("holders") is not None:
            info["holders"] = data.get("holders")
        w24 = (data.get("windows") or {}).get("24h") or {}
        b, s = w24.get("buyVolumeUsd"), w24.get("sellVolumeUsd")
        if b is not None or s is not None:
            info["fomo_vol24"] = (b or 0) + (s or 0)
    # DexScreener -> market cap + 24h volume (free, no key)
    data, _ = _http_json(
        f"https://api.dexscreener.com/latest/dex/tokens/{urllib.parse.quote(address)}"
    )
    pairs = (data or {}).get("pairs") or []
    if pairs:
        c = DEX_CHAINS.get(norm_chain(chain), norm_chain(chain))
        cands = [p for p in pairs if (p.get("chainId") or "").lower() == c] or pairs
        p = max(cands, key=lambda x: ((x.get("liquidity") or {}).get("usd") or 0))
        info["market_cap"] = p.get("marketCap") or p.get("fdv")
        info["volume_24h"] = (p.get("volume") or {}).get("h24")
        info["price_usd"] = p.get("priceUsd")
    if info["volume_24h"] is None:
        info["volume_24h"] = info.get("fomo_vol24")
    return info


def _fmt_money(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "غير متوفر"
    if v >= 1e9:
        return f"${v / 1e9:.2f}B"
    if v >= 1e6:
        return f"${v / 1e6:.2f}M"
    if v >= 1e3:
        return f"${v / 1e3:.1f}K"
    return f"${v:,.2f}" if v < 10 else f"${v:,.0f}"


def _fmt_count(v):
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return "غير متوفر"


LIBYA_TZ = timezone(timedelta(hours=2))


def _fmt_time(ts):
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt.astimezone(LIBYA_TZ).strftime("%H:%M")
    except Exception:
        return "-"


def build_alert(handles, sample, current, info=None, events=None, gmgn_handles=None):
    info = info or {}
    gmgn_handles = gmgn_handles or set()
    key_addr = sample.get("address") or "-"
    sym = str(sample.get("symbol") or key_addr)
    chain = str(sample.get("chain") or "?")
    links = token_links(chain, key_addr)
    lines = [
        "🚨 <b>تنبيه شراء FOMO</b>",
        f"العملة: <b>{html.escape(sym)}</b>",
        f"الشبكة: {html.escape(chain)}",
        f"العنوان: <code>{html.escape(str(key_addr))}</code>",
        f"💰 القيمة السوقية: {_fmt_money(info.get('market_cap'))}",
        f"📊 الفوليوم (24س): {_fmt_money(info.get('volume_24h'))}",
        f"👥 الهولدرز: {_fmt_count(info.get('holders'))}",
        f"المحافظ ({len(handles)}):",
    ]
    if events:
        per = {}
        for ev in events:
            h = (ev.get("handle") or "").strip()
            if not h:
                continue
            d = per.setdefault(h, {"usd": 0.0, "has_usd": False, "ts": ev.get("ts"), "count": 0})
            d["count"] += 1
            try:
                if ev.get("usd") is not None:
                    d["usd"] += float(ev["usd"])
                    d["has_usd"] = True
            except (TypeError, ValueError):
                pass
            if ev.get("ts"):
                d["ts"] = ev["ts"]
        for h in sorted(per):
            d = per[h]
            amt = _fmt_money(d["usd"]) if d["has_usd"] else "غير متوفر"
            cnt = f" ×{d['count']}" if d["count"] > 1 else ""
            badge = " 🧠GMGN" if h in gmgn_handles else ""
            lines.append(f"• @{html.escape(h)}{badge} — {amt}{cnt} — {_fmt_time(d.get('ts'))} (ليبيا)")
    else:
        lines.append("• " + ", ".join("@" + html.escape(h) for h in handles))
    if links:
        lines.append("روابط: " + " · ".join(
            f'<a href="{html.escape(u, quote=True)}">{lbl}</a>' for lbl, u in links))
    lines.append(f"النافذة: آخر {WINDOW_MINUTES} دقيقة")
    local_now = current.astimezone(LIBYA_TZ)
    lines.append(f"وقت التنبيه: {local_now.strftime('%d/%m %H:%M')} (ليبيا) · {current.strftime('%H:%M')} UTC")
    rows = []
    if key_addr and key_addr != "-":
        rows.append([{"text": "📋 نسخ عنوان العقد", "copy_text": {"text": str(key_addr)}}])
    if links:
        rows.append([{"text": lbl, "url": u} for lbl, u in links])
    g = GMGN_CHAINS.get(norm_chain(chain), "sol")
    rows.append([{"text": "🧠 GMGN أفضل المحافظ",
                  "url": f"https://gmgn.ai/rank?chain={g}"}])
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
    gmgn_handles, gmgn_ids = set(), set()
    if os.path.exists(GMGN_CSV):
        with open(GMGN_CSV, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if (row.get("found") or "").strip().lower() != "true":
                    continue
                h = (row.get("handle") or "").strip().lower()
                uid = (row.get("userId") or "").strip()
                if h:
                    out.add(h)
                    gmgn_handles.add(h)
                if uid:
                    gmgn_ids.add(uid)
    return out, gmgn_handles, gmgn_ids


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

    watched, gmgn_handles, gmgn_ids = load_watched()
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
        uid = str(a.get("userId") or "").strip()
        if handle not in watched and uid not in gmgn_ids:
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
        usd = a.get("tradeUsd")
        if usd is None:
            usd = a.get("usdValue")
        try:
            usd = float(usd) if usd is not None else None
        except (TypeError, ValueError):
            usd = None
        recent.setdefault(key, []).append({
            "ts": ts.isoformat(), "handle": handle, "symbol": sym,
            "address": addr or "-", "chain": chain, "usd": usd,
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
        info = fetch_token_info(sample["chain"], sample["address"])
        msg, markup = build_alert(handles, sample, current, info, in_win, gmgn_handles)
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

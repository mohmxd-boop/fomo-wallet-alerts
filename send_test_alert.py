#!/usr/bin/env python3
"""Send a one-off test alert (preview) to the Telegram group.

Used by the "Send test alert" workflow. Builds the same alert the watcher
would send for a two-wallet BONK buy, labels it as a test, and sends it
with all inline buttons.
"""
import os, sys, json, urllib.request
from datetime import timedelta
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import fomo_watch as w

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT = os.environ["TELEGRAM_CHAT_ID"]

now = w.now()
t1 = (now - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
t2 = (now - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")

sample = {"address": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
          "symbol": "BONK", "chain": "solana"}
events = [
    {"handle": "unipcs", "usd": 4200, "ts": t1},
    {"handle": "gameplay", "usd": 1800, "ts": t2},
]
info = {"market_cap": 1.2e9, "volume_24h": 3.4e7, "holders": 123456}
gmgn_handles = {"gameplay"}
msg, markup = w.build_alert(["unipcs", "gameplay"], sample, now, info,
                            events, gmgn_handles)
text = "🧪 معاينة تنبيه (تجريبي)\n" + msg

payload = {"chat_id": CHAT, "text": text, "parse_mode": "HTML",
           "disable_web_page_preview": True}
if markup:
    payload["reply_markup"] = markup

req = urllib.request.Request(
    f"https://api.telegram.org/bot{TOKEN}/sendMessage",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(req, timeout=25) as r:
    res = json.load(r)
print(res)

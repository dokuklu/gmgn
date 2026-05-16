import time, requests, os

BOT_TOKEN = os.environ["8066470841:AAGjynQNVituyrMHROhmJ3sg3azeUgi-Gc8"]
CHAT_ID   = os.environ["1292935076"]
PROXY_URL = os.environ.get("PROXY_URL", "https://gmgn.onrender.com")

RISK_ESIK = 35  # bu altı = bildirim gönder

def check():
    try:
        r = requests.get(f"{PROXY_URL}/trending", timeout=15).json()
        tokens = r.get("data", {}).get("rank", [])
        for token in tokens[:10]:
            addr = token.get("address") or token.get("base_address")
            if not addr:
                continue
            risk = requests.get(f"{PROXY_URL}/risk/{addr}", timeout=15).json()
            score = risk.get("risk_score", 99)
            if score <= RISK_ESIK:
                msg = (
                    f"✅ *Düşük Risk Token!*\n"
                    f"🪙 {token.get('symbol', addr[:8])}\n"
                    f"📊 Risk Skoru: {score}\n"
                    f"📝 {risk.get('verdict')}\n"
                    f"💧 Liq: ${risk['details'].get('liquidity_usd', 0):,.0f}\n"
                    f"🔗 `{addr}`"
                )
                requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                    json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "Markdown"},
                    timeout=10
                )
    except Exception as e:
        print(f"Hata: {e}")

while True:
    check()
    time.sleep(300)  # her 5 dakikada bir

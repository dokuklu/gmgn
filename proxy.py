"""
GMGN Proxy Server
-----------------
Tarayıcıdan gelen istekleri GMGN'ye iletir, CORS sorununu çözer.
Çalıştır: python proxy.py
Adres:    http://localhost:5050
"""

from flask import Flask, request, jsonify
import requests

app = Flask(__name__)

GMGN_BASE = "https://gmgn.ai"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://gmgn.ai/",
    "Origin": "https://gmgn.ai",
}

def cors(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    return response

@app.after_request
def add_cors(response):
    return cors(response)

@app.route("/gmgn/<path:path>", methods=["GET", "OPTIONS"])
def proxy(path):
    if request.method == "OPTIONS":
        return cors(jsonify({}))

    url = f"{GMGN_BASE}/{path}"
    params = dict(request.args)

    # Authorization header varsa ilet
    headers = dict(HEADERS)
    auth = request.headers.get("Authorization")
    if auth:
        headers["Authorization"] = auth

    try:
        r = requests.get(url, headers=headers, params=params, timeout=10)
        try:
            data = r.json()
        except Exception:
            data = {"raw": r.text, "status": r.status_code}
        return jsonify(data), r.status_code
    except requests.exceptions.Timeout:
        return jsonify({"error": "GMGN isteği zaman aşımına uğradı"}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({"error": "GMGN'ye bağlanılamadı"}), 502
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── Hazır endpointler ──────────────────────────────────────────────────────────

@app.route("/token/<token_address>")
def token_stat(token_address):
    """Tek token istatistiği"""
    url = f"{GMGN_BASE}/defi/quotation/v1/tokens/sol/{token_address}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        return jsonify(r.json()), r.status_code
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/trending")
def trending():
    """1s içinde en çok işlem gören tokenlar"""
    period = request.args.get("period", "1h")  # 1h, 6h, 24h
    url = f"{GMGN_BASE}/defi/quotation/v1/rank/sol/swaps/{period}"
    params = {"orderby": "swaps", "direction": "desc", "limit": 50}
    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=10)
        return jsonify(r.json()), r.status_code
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/new_tokens")
def new_tokens():
    """Son oluşturulan Solana tokenları"""
    url = f"{GMGN_BASE}/defi/quotation/v1/pairs/sol/new_pairs"
    params = {"limit": 50, "orderby": "open_timestamp", "direction": "desc"}
    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=10)
        return jsonify(r.json()), r.status_code
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/graduated")
def graduated():
    """Pump.fun'dan Raydium'a mezun olmuş tokenlar (bonding curve %100)"""
    url = f"{GMGN_BASE}/defi/quotation/v1/pairs/sol/new_pairs"
    params = {
        "limit": 100,
        "orderby": "open_timestamp",
        "direction": "desc",
        "filters[]": "pump"   # pump.fun graduated filtresi
    }
    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=10)
        data = r.json()
        # Ek güvenlik: launchpad=pump ve graduate_timestamp dolu olanları filtrele
        pairs = data.get("data", {}).get("pairs", [])
        graduated = [
            p for p in pairs
            if p.get("launchpad") == "pump" and p.get("graduate_timestamp")
        ]
        return jsonify({"code": 0, "data": {"pairs": graduated}}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/whales")
def whales():
    """Yeni coinlerde büyük alımlar — eşik: min_usd parametresi"""
    min_usd = float(request.args.get("min_usd", 10000))
    # Yeni token listesi çek
    url = f"{GMGN_BASE}/defi/quotation/v1/pairs/sol/new_pairs"
    params = {"limit": 100, "orderby": "open_timestamp", "direction": "desc"}
    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=10)
        pairs = r.json().get("data", {}).get("pairs", [])
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    # Her token için büyük alım hacmini kontrol et
    whale_hits = []
    for p in pairs:
        addr = p.get("base_address") or p.get("address")
        if not addr:
            continue
        try:
            tr = requests.get(
                f"{GMGN_BASE}/defi/quotation/v1/tokens/sol/{addr}",
                headers=HEADERS, timeout=6
            )
            td = tr.json().get("data", {})
            # volume_5m veya buy_volume_5m alanını kontrol et
            vol5m = float(td.get("buy_volume_5m") or td.get("volume_5m") or 0)
            buys  = int(td.get("buys") or 0)
            mcap  = float(p.get("market_cap") or 0)
            if vol5m >= min_usd or (buys > 0 and mcap > 0 and vol5m > 0):
                whale_hits.append({
                    **p,
                    "gmgn": td,
                    "buy_volume_5m": vol5m,
                    "hot_level": td.get("hot_level", 0),
                    "holder_count": td.get("holder_count", 0),
                })
        except Exception:
            continue

    whale_hits.sort(key=lambda x: x.get("buy_volume_5m", 0), reverse=True)
    return jsonify({"code": 0, "data": {"pairs": whale_hits[:40]}}), 200

RUGCHECK_BASE = "https://api.rugcheck.xyz/v1"
RUGCHECK_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0",
}

def fetch_rugcheck(token_address):
    """
    Rugcheck API'den token raporu çek.
    Döndürür: {
      score         : int  (0=güvenli, 1000=tehlikeli),
      risks         : [{name, description, level, score}],
      liq_locked    : bool,
      liq_burned    : bool,
      liq_lock_pct  : float,   # kilitli liq yüzdesi
      liq_burn_pct  : float,   # yakılmış liq yüzdesi
      liq_lock_until: str|None, # kilit bitiş tarihi
      rugged        : bool,
      raw           : dict
    }
    """
    try:
        r = requests.get(
            f"{RUGCHECK_BASE}/tokens/{token_address}/report/summary",
            headers=RUGCHECK_HEADERS,
            timeout=10
        )
        if r.status_code != 200:
            return None
        data = r.json()

        risks = data.get("risks", [])

        # Likidite durumunu markets listesinden çıkar
        liq_locked    = False
        liq_burned    = False
        liq_lock_pct  = 0.0
        liq_burn_pct  = 0.0
        liq_lock_until = None

        for market in data.get("markets", []):
            lp = market.get("lp", {})
            # Yakılmış LP
            burned = lp.get("lpBurned") or lp.get("burned", False)
            burn_pct = float(lp.get("burnPct") or lp.get("lpBurnedPct") or 0)
            if burned or burn_pct > 0:
                liq_burned   = True
                liq_burn_pct = max(liq_burn_pct, burn_pct)

            # Kilitli LP
            locked = lp.get("lpLocked") or lp.get("locked", False)
            lock_pct = float(lp.get("lockPct") or lp.get("lpLockedPct") or 0)
            lock_until = lp.get("lockExpiry") or lp.get("lockedUntil")
            if locked or lock_pct > 0:
                liq_locked    = True
                liq_lock_pct  = max(liq_lock_pct, lock_pct)
                if lock_until and not liq_lock_until:
                    liq_lock_until = str(lock_until)

        # Eski format fallback (bazı tokenlar farklı alan adı döndürür)
        if not liq_burned and not liq_locked:
            for risk in risks:
                name = (risk.get("name") or "").lower()
                if "burned" in name or "burn" in name:
                    liq_burned = True
                elif "locked" in name or "lock" in name:
                    liq_locked = True

        return {
            "score"         : data.get("score", 0),
            "risks"         : risks,
            "liq_locked"    : liq_locked,
            "liq_burned"    : liq_burned,
            "liq_lock_pct"  : round(liq_lock_pct, 1),
            "liq_burn_pct"  : round(liq_burn_pct, 1),
            "liq_lock_until": liq_lock_until,
            "rugged"        : data.get("rugged", False),
            "raw"           : data,
        }
    except Exception:
        return None


@app.route("/rugcheck/<token_address>")
def rugcheck(token_address):
    """Rugcheck.xyz'den ham rapor döndür — CORS proxy"""
    result = fetch_rugcheck(token_address)
    if result is None:
        return jsonify({"error": "Rugcheck verisi alınamadı"}), 502
    return jsonify(result), 200


@app.route("/risk/<token_address>")
def risk(token_address):
    """
    4 Kural Risk Analizi  +  Rugcheck Likidite Doğrulaması
    ─────────────────────────────────────────────────────────
    Kural 1 — Likidite Eşiği    : liq < $50K ise tehlike
    Kural 2 — Top Holder        : top10 > %30 ise tehlike
    Kural 3 — Dev / Burn/Lock   : GMGN + Rugcheck çapraz doğrulama
    Kural 4 — Ani Satış Alarmı  : sell_vol_5m / buy_vol_5m > 3
    ─────────────────────────────────────────────────────────
    """
    token_url = f"{GMGN_BASE}/defi/quotation/v1/tokens/sol/{token_address}"

    try:
        tr = requests.get(token_url, headers=HEADERS, timeout=10)
        td = tr.json().get("data", {})
    except Exception as e:
        return jsonify({"error": f"Token verisi alınamadı: {e}"}), 500

    # Rugcheck paralel çek (timeout kısa tutuldu, hata olursa None)
    rc = fetch_rugcheck(token_address)

    flags      = []
    risk_score = 0

    # ── Kural 1: Likidite Eşiği ──────────────────────────────
    liq  = float(td.get("liquidity") or 0)
    mcap = float(td.get("market_cap") or 0)
    liq_ok = liq >= 50_000
    mcap_liq_ratio = (mcap / liq) if liq > 0 else 999

    if not liq_ok:
        flags.append("LIQ_LOW")
        risk_score += 35
    if mcap_liq_ratio > 10:
        flags.append("MCAP_LIQ_RATIO")
        risk_score += 20

    # ── Kural 2: Top Holder Konsantrasyonu ───────────────────
    top10_rate = float(td.get("top_10_holder_rate") or 0)
    if top10_rate > 0.30:
        flags.append("TOP10_CONCENTRATED")
        risk_score += 30
    elif top10_rate > 0.20:
        flags.append("TOP10_MODERATE")
        risk_score += 15

    # ── Kural 3: Dev / Burn / Lock — Rugcheck öncelikli ──────
    gmgn_burned  = td.get("burn_status") == "burn"
    dev_close    = td.get("creator_close") in (True, "true", 1)
    dev_burn_r   = float(td.get("dev_token_burn_ratio") or 0)

    # Rugcheck varsa ondan al, yoksa GMGN fallback
    rc_burned     = rc["liq_burned"]    if rc else gmgn_burned
    rc_locked     = rc["liq_locked"]    if rc else False
    rc_lock_pct   = rc["liq_lock_pct"]  if rc else 0.0
    rc_burn_pct   = rc["liq_burn_pct"]  if rc else 0.0
    rc_lock_until = rc["liq_lock_until"] if rc else None
    rc_score      = rc["score"]          if rc else None
    rc_rugged     = rc["rugged"]         if rc else False
    rc_risks      = rc["risks"]          if rc else []

    liq_safe = rc_burned or (rc_locked and rc_lock_pct >= 80)

    if not liq_safe:
        flags.append("LIQ_NOT_SECURED")
        risk_score += 25
    elif rc_locked and not rc_burned:
        flags.append("LIQ_LOCKED_TEMP")   # kilitli ama geçici
        risk_score += 8

    if dev_close:
        flags.append("DEV_SOLD")
        risk_score += 25
    if dev_burn_r < 0.5 and not liq_safe:
        flags.append("DEV_TOKEN_NOT_BURNED")
        risk_score += 10
    if rc_rugged:
        flags.append("RUGGED")
        risk_score += 50

    # Rugcheck'in kendi risk skorunu da ekle
    if rc_score is not None and rc_score >= 500:
        risk_score += min(20, rc_score // 50)
        flags.append(f"RUGCHECK_SCORE_{rc_score}")

    # ── Kural 4: Ani Satış Alarmı ────────────────────────────
    buy_vol_5m  = float(td.get("buy_volume_5m")  or 0)
    sell_vol_5m = float(td.get("sell_volume_5m") or 0)
    dump_ratio  = (sell_vol_5m / buy_vol_5m) if buy_vol_5m > 0 else (10 if sell_vol_5m > 0 else 0)

    if dump_ratio >= 5:
        flags.append("DUMP_CRITICAL")
        risk_score += 40
    elif dump_ratio >= 3:
        flags.append("DUMP_WARNING")
        risk_score += 25
    elif dump_ratio >= 2:
        flags.append("DUMP_WATCH")
        risk_score += 10

    risk_score = min(100, risk_score)

    if risk_score >= 70:
        verdict = "YÜKSEK RİSK — Giriş yapma"
    elif risk_score >= 40:
        verdict = "ORTA RİSK — Dikkatli ol, küçük pozisyon"
    else:
        verdict = "DÜŞÜK RİSK — Görece güvenli"

    return jsonify({
        "token"     : token_address,
        "risk_score": risk_score,
        "verdict"   : verdict,
        "flags"     : flags,
        "details"   : {
            "liquidity_usd"       : liq,
            "mcap_usd"            : mcap,
            "mcap_liq_ratio"      : round(mcap_liq_ratio, 1),
            "top10_holder_pct"    : round(top10_rate * 100, 1),
            # Rugcheck likidite durumu
            "liq_burned"          : rc_burned,
            "liq_locked"          : rc_locked,
            "liq_lock_pct"        : rc_lock_pct,
            "liq_burn_pct"        : rc_burn_pct,
            "liq_lock_until"      : rc_lock_until,
            "liq_safe"            : liq_safe,
            # Dev
            "dev_sold"            : dev_close,
            "dev_burn_ratio_pct"  : round(dev_burn_r * 100, 1),
            # Rugcheck genel
            "rugcheck_score"      : rc_score,
            "rugcheck_risks"      : [r.get("name") for r in rc_risks[:5]],
            "rugged"              : rc_rugged,
            # Satış baskısı
            "buy_vol_5m"          : buy_vol_5m,
            "sell_vol_5m"         : sell_vol_5m,
            "dump_ratio"          : round(dump_ratio, 2),
            "rugcheck_available"  : rc is not None,
        }
    }), 200


@app.route("/health")
def health():
    return jsonify({"status": "ok", "proxy": "GMGN Proxy v1.3"})


if __name__ == "__main__":
    print("\n🚀 GMGN Proxy başlatılıyor...")
    print("📡 Adres      : http://localhost:5050")
    print("🔗 Test       : http://localhost:5050/health")
    print("🔗 Trend      : http://localhost:5050/trending")
    print("🛡  Risk       : http://localhost:5050/risk/<token_address>")
    print("🔍 Rugcheck   : http://localhost:5050/rugcheck/<token_address>")
    print("📋 Genel      : http://localhost:5050/gmgn/defi/quotation/v1/...\n")
    import os
    port = int(os.environ.get("PORT", 5050))
    app.run(host="0.0.0.0", port=port, debug=False)

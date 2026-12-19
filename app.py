import os
import time
from datetime import datetime, timedelta, timezone
from flask import Flask, request, jsonify
import yfinance as yf

app = Flask(__name__)


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
    return response


KSA_TZ = timezone(timedelta(hours=3))

# Popular Saudi Tadawul (TASI) Stocks — user can also search ANY 4-digit code (e.g. 4013, 2380)
SAUDI_STOCKS = [
    {"symbol": "2222", "name": "Saudi Aramco", "sector": "Energy"},
    {"symbol": "1120", "name": "Al Rajhi Bank", "sector": "Banks"},
    {"symbol": "1180", "name": "Saudi National Bank (SNB)", "sector": "Banks"},
    {"symbol": "2010", "name": "SABIC", "sector": "Materials"},
    {"symbol": "7010", "name": "STC (Saudi Telecom)", "sector": "Telecom"},
    {"symbol": "1211", "name": "Ma'aden (Saudi Arabian Mining)", "sector": "Materials"},
    {"symbol": "2280", "name": "Almarai", "sector": "Food"},
    {"symbol": "1010", "name": "Riyad Bank", "sector": "Banks"},
    {"symbol": "1150", "name": "Alinma Bank", "sector": "Banks"},
    {"symbol": "1060", "name": "Saudi Awwal Bank (SAB)", "sector": "Banks"},
    {"symbol": "2020", "name": "SABIC Agri-Nutrients", "sector": "Materials"},
    {"symbol": "4190", "name": "Jarir Marketing", "sector": "Retail"},
    {"symbol": "4001", "name": "Abdullah Al Othaim Markets", "sector": "Retail"},
    {"symbol": "4002", "name": "Mouwasat Medical Services", "sector": "Healthcare"},
    {"symbol": "4003", "name": "Extra (United Electronics)", "sector": "Retail"},
    {"symbol": "4004", "name": "Dallah Healthcare", "sector": "Healthcare"},
    {"symbol": "4013", "name": "Dr. Sulaiman Al Habib", "sector": "Healthcare"},
    {"symbol": "5110", "name": "Saudi Electricity (SEC)", "sector": "Utilities"},
    {"symbol": "2082", "name": "ACWA Power", "sector": "Utilities"},
    {"symbol": "7020", "name": "Mobily (Etihad Etisalat)", "sector": "Telecom"},
    {"symbol": "7030", "name": "Zain KSA", "sector": "Telecom"},
    {"symbol": "7203", "name": "Elm Company", "sector": "Tech"},
    {"symbol": "7202", "name": "Solutions by STC", "sector": "Tech"},
    {"symbol": "4300", "name": "Dar Al Arkan", "sector": "Real Estate"},
    {"symbol": "4250", "name": "Jabal Omar", "sector": "Real Estate"},
    {"symbol": "2380", "name": "Petro Rabigh", "sector": "Energy"},
    {"symbol": "2290", "name": "Yansab", "sector": "Materials"},
    {"symbol": "1050", "name": "Banque Saudi Fransi", "sector": "Banks"},
    {"symbol": "1080", "name": "Arab National Bank (ANB)", "sector": "Banks"},
    {"symbol": "8010", "name": "Tawuniya", "sector": "Insurance"},
    {"symbol": "8210", "name": "Bupa Arabia", "sector": "Insurance"},
    {"symbol": "4030", "name": "Bahri", "sector": "Energy"},
    {"symbol": "2050", "name": "Savola Group", "sector": "Food"},
    {"symbol": "1830", "name": "Leejam Sports", "sector": "Consumer"},
    {"symbol": "4261", "name": "Theeb Rent a Car", "sector": "Transport"},
    {"symbol": "1303", "name": "Electrical Industries", "sector": "Capital Goods"},
]

STOCK_MAP = {s["symbol"]: s for s in SAUDI_STOCKS}

INDEX_MAP = {
    "TASI": "^TASI.SR",
    "^TASI.SR": "^TASI.SR",
    "TADAWUL": "^TASI.SR",
}

CACHE = {}


def _cache_get(key, ttl):
    item = CACHE.get(key)
    if item and (time.time() - item["ts"]) < ttl:
        return item["data"]
    return None


def _cache_set(key, data):
    CACHE[key] = {"ts": time.time(), "data": data}


def to_yf_ticker(symbol):
    s = str(symbol or "").upper().strip()
    if s in INDEX_MAP:
        return INDEX_MAP[s], "TASI"
    if s.endswith(".SR"):
        return s, s[:-3]
    clean = s.replace(" ", "")
    return f"{clean}.SR", clean


def fetch_candles_yf(yf_sym, tf):
    try:
        t = yf.Ticker(yf_sym)
        if tf == "1D":
            df = t.history(period="5d", interval="5m")
            if df is None or df.empty:
                df = t.history(period="1mo", interval="15m")
        elif tf == "5D":
            df = t.history(period="10d", interval="15m")
        elif tf == "1M":
            df = t.history(period="1mo", interval="1d")
        else:
            df = t.history(period="3mo", interval="1d")

        if df is None or df.empty:
            df = t.history(period="1mo", interval="1d")
        if df is None or df.empty:
            return []

        candles = []
        for idx, row in df.iterrows():
            ts = int(idx.timestamp())
            o = float(row.get("Open") or 0)
            h = float(row.get("High") or 0)
            l = float(row.get("Low") or 0)
            c = float(row.get("Close") or 0)
            v = int(row.get("Volume") or 0)
            if c > 0:
                candles.append({
                    "time": ts,
                    "open": round(o, 2),
                    "high": round(h, 2),
                    "low": round(l, 2),
                    "close": round(c, 2),
                    "volume": v
                })

        if tf == "1D" and len(candles) > 10:
            last_day = datetime.fromtimestamp(candles[-1]["time"], tz=KSA_TZ).date()
            day_candles = [x for x in candles if datetime.fromtimestamp(x["time"], tz=KSA_TZ).date() == last_day]
            if len(day_candles) >= 5:
                return day_candles
        return candles
    except Exception:
        return []


def fetch_daily_2d_yf(yf_sym):
    try:
        df = yf.Ticker(yf_sym).history(period="10d", interval="1d")
        if df is None or df.empty:
            return 0.0, 0.0, 0.0, 0.0, 0.0, (0.0, 0.0)
        last = df.iloc[-1]
        prev = df.iloc[-2] if len(df) >= 2 else last
        last_open = float(last.get("Open") or 0)
        last_high = float(last.get("High") or 0)
        last_low = float(last.get("Low") or 0)
        last_close = float(last.get("Close") or 0)
        prev_close = float(prev.get("Close") or last_close)
        two_h = max(last_high, float(prev.get("High") or last_high))
        two_l = min(last_low, float(prev.get("Low") or last_low))
        return last_open, last_high, last_low, last_close, prev_close, (two_h, two_l)
    except Exception:
        return 0.0, 0.0, 0.0, 0.0, 0.0, (0.0, 0.0)


# ==============================================================================
# 10-IN-1 INSTITUTIONAL & TECHNICAL ENGINE (KSA / UTC+3)
# ==============================================================================

def _ema_series(values, period):
    if not values:
        return []
    k = 2.0 / (period + 1.0)
    out = [values[0]]
    for v in values[1:]:
        out.append((v * k) + (out[-1] * (1.0 - k)))
    return out


def _sma_series(values, period):
    out = []
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= period:
            running -= values[i - period]
        denom = period if i >= period - 1 else (i + 1)
        out.append(running / denom)
    return out


def _rsi_series(closes, period=14):
    n = len(closes)
    if n == 0:
        return []
    rsis = [50.0] * n
    if n <= period:
        return rsis
    gains, losses = [], []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    rsis[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + (avg_gain / avg_loss)))
    for i in range(period + 1, n):
        diff = closes[i] - closes[i - 1]
        g, l = max(diff, 0.0), max(-diff, 0.0)
        avg_gain = ((avg_gain * (period - 1)) + g) / period
        avg_loss = ((avg_loss * (period - 1)) + l) / period
        rsis[i] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + (avg_gain / avg_loss)))
    return rsis


def _find_swings(candles, left=3, right=2):
    highs, lows = [], []
    n = len(candles)
    for i in range(left, n - right):
        h, l = candles[i]["high"], candles[i]["low"]
        if all(h >= candles[j]["high"] for j in range(i - left, i + right + 1) if j != i):
            highs.append((i, candles[i]["time"], h))
        if all(l <= candles[j]["low"] for j in range(i - left, i + right + 1) if j != i):
            lows.append((i, candles[i]["time"], l))
    return highs, lows


def compute_pro_analysis(candles):
    if not candles or len(candles) < 5:
        return {"ready": False, "verdict": "WAIT", "score": 0, "summary": "Insufficient candle history."}

    closes = [c["close"] for c in candles]
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    last = candles[-1]
    curr_price = last["close"]

    # 1. VWAP (resets per KSA trading date)
    vwap_line = []
    cum_pv, cum_vol, active_day = 0.0, 0.0, None
    for c in candles:
        c_day = datetime.fromtimestamp(c["time"], tz=KSA_TZ).date()
        if c_day != active_day:
            active_day, cum_pv, cum_vol = c_day, 0.0, 0.0
        typical = (c["high"] + c["low"] + c["close"]) / 3.0
        v = c["volume"] if c["volume"] > 0 else 1
        cum_pv += typical * v
        cum_vol += v
        vwap_line.append({"time": c["time"], "value": round(cum_pv / cum_vol, 2)})
    curr_vwap = vwap_line[-1]["value"]
    vwap_bias = "BUY" if curr_price >= curr_vwap else "SELL"

    # 2. MA Crossover (EMA 9 / 21)
    ema9 = _ema_series(closes, 9)
    ema21 = _ema_series(closes, 21)
    sma50 = _sma_series(closes, 50)
    sma200 = _sma_series(closes, 200)
    ema9_line = [{"time": candles[i]["time"], "value": round(ema9[i], 2)} for i in range(len(candles))]
    ema21_line = [{"time": candles[i]["time"], "value": round(ema21[i], 2)} for i in range(len(candles))]
    ma_cross_event = "NONE"
    if len(candles) >= 3:
        if ema9[-2] <= ema21[-2] and ema9[-1] > ema21[-1]:
            ma_cross_event = "GOLDEN_BULLISH_CROSS"
        elif ema9[-2] >= ema21[-2] and ema9[-1] < ema21[-1]:
            ma_cross_event = "DEATH_BEARISH_CROSS"
    ma_bias = "BUY" if ema9[-1] > ema21[-1] else "SELL"

    # 3. Swings
    swing_highs, swing_lows = _find_swings(candles, left=3, right=2)
    win_highs, win_lows = highs[-60:], lows[-60:]
    recent_high, recent_low = max(win_highs), min(win_lows)
    last_sh = swing_highs[-1][2] if swing_highs else recent_high
    last_sl = swing_lows[-1][2] if swing_lows else recent_low

    # 4. SMC
    smc_structure = "RANGE"
    if curr_price > last_sh:
        smc_structure = "BULLISH_BOS"
    elif curr_price < last_sl:
        smc_structure = "BEARISH_BOS"
    elif len(swing_highs) >= 2 and len(swing_lows) >= 2:
        if swing_highs[-1][2] > swing_highs[-2][2] and swing_lows[-1][2] > swing_lows[-2][2]:
            smc_structure = "UPTREND_HH_HL"
        elif swing_highs[-1][2] < swing_highs[-2][2] and swing_lows[-1][2] < swing_lows[-2][2]:
            smc_structure = "DOWNTREND_LH_LL"
        else:
            smc_structure = "CHOCH_TRANSITION"
    smc_bias = "BUY" if smc_structure in ("BULLISH_BOS", "UPTREND_HH_HL") else ("SELL" if smc_structure in ("BEARISH_BOS", "DOWNTREND_LH_LL") else "NEUTRAL")

    # 5. ICT (KSA Killzones + FVG)
    now_ksa = datetime.now(KSA_TZ)
    hm = now_ksa.hour * 60 + now_ksa.minute
    if 600 <= hm <= 690:       # 10:00 - 11:30 KSA
        ict_session = "TADAWUL_OPEN_KZ"
    elif 690 < hm <= 840:       # 11:30 - 14:00 KSA
        ict_session = "LONDON_OVERLAP_KZ"
    elif 840 < hm <= 900:       # 14:00 - 15:00 KSA
        ict_session = "TADAWUL_CLOSE_KZ"
    else:
        ict_session = "OFF_SESSION"

    fvgs = []
    for i in range(2, len(candles)):
        c0, c2 = candles[i - 2], candles[i]
        if c2["low"] > c0["high"] and curr_price >= c0["high"]:
            fvgs.append({"type": "BULLISH_FVG", "top": round(c2["low"], 2), "bottom": round(c0["high"], 2), "time": candles[i - 1]["time"]})
        elif c2["high"] < c0["low"] and curr_price <= c0["low"]:
            fvgs.append({"type": "BEARISH_FVG", "top": round(c0["low"], 2), "bottom": round(c2["high"], 2), "time": candles[i - 1]["time"]})
    active_fvgs = fvgs[-4:]
    ict_bias = "BUY" if (active_fvgs and active_fvgs[-1]["type"] == "BULLISH_FVG") else ("SELL" if (active_fvgs and active_fvgs[-1]["type"] == "BEARISH_FVG") else "NEUTRAL")

    # 6. Order Blocks
    order_blocks = []
    for i in range(1, len(candles) - 2):
        c, nxt = candles[i], candles[i + 1]
        bc, bn = abs(c["close"] - c["open"]), abs(nxt["close"] - nxt["open"])
        if bc > 0 and bn > bc * 1.8:
            if c["close"] < c["open"] and nxt["close"] > nxt["open"] and curr_price >= c["low"]:
                order_blocks.append({"type": "BULLISH_OB", "top": round(c["high"], 2), "bottom": round(c["low"], 2), "time": c["time"]})
            elif c["close"] > c["open"] and nxt["close"] < nxt["open"] and curr_price <= c["high"]:
                order_blocks.append({"type": "BEARISH_OB", "top": round(c["high"], 2), "bottom": round(c["low"], 2), "time": c["time"]})
    active_obs = order_blocks[-4:]
    ob_bias = "BUY" if (active_obs and active_obs[-1]["type"] == "BULLISH_OB") else ("SELL" if (active_obs and active_obs[-1]["type"] == "BEARISH_OB") else "NEUTRAL")

    # 7. Fibonacci
    fib_diff = max(recent_high - recent_low, 0.01)
    is_upswing = win_highs.index(recent_high) >= win_lows.index(recent_low)
    if is_upswing:
        fib_levels = {
            "0.0": round(recent_high, 2),
            "38.2": round(recent_high - 0.382 * fib_diff, 2),
            "50.0": round(recent_high - 0.500 * fib_diff, 2),
            "61.8": round(recent_high - 0.618 * fib_diff, 2),
            "100.0": round(recent_low, 2)
        }
    else:
        fib_levels = {
            "0.0": round(recent_low, 2),
            "38.2": round(recent_low + 0.382 * fib_diff, 2),
            "50.0": round(recent_low + 0.500 * fib_diff, 2),
            "61.8": round(recent_low + 0.618 * fib_diff, 2),
            "100.0": round(recent_high, 2)
        }
    fib_bias = "BUY" if curr_price >= fib_levels["50.0"] else "SELL"

    # 8. Breakouts
    lookback = candles[-21:-1] if len(candles) >= 21 else candles[:-1]
    res_level = max(c["high"] for c in lookback)
    sup_level = min(c["low"] for c in lookback)
    avg_vol = sum(c["volume"] for c in lookback) / max(len(lookback), 1)
    vol_ratio = round((last["volume"] / avg_vol), 2) if avg_vol > 0 else 1.0
    if curr_price > res_level:
        breakout_status, breakout_bias = "BULLISH_BREAKOUT", "BUY"
    elif curr_price < sup_level:
        breakout_status, breakout_bias = "BEARISH_BREAKDOWN", "SELL"
    else:
        breakout_status, breakout_bias = "INSIDE_RANGE", "NEUTRAL"

    # 9. RSI Divergence
    rsi_vals = _rsi_series(closes, 14)
    curr_rsi = round(rsi_vals[-1], 2)
    rsi_div = "NONE"
    if len(swing_lows) >= 2:
        i1, _, p1 = swing_lows[-2]
        i2, _, p2 = swing_lows[-1]
        if p2 < p1 and rsi_vals[i2] > rsi_vals[i1]:
            rsi_div = "BULLISH_DIVERGENCE"
    if rsi_div == "NONE" and len(swing_highs) >= 2:
        i1, _, p1 = swing_highs[-2]
        i2, _, p2 = swing_highs[-1]
        if p2 > p1 and rsi_vals[i2] < rsi_vals[i1]:
            rsi_div = "BEARISH_DIVERGENCE"
    if rsi_div == "BULLISH_DIVERGENCE" or curr_rsi < 35:
        rsi_bias = "BUY"
    elif rsi_div == "BEARISH_DIVERGENCE" or curr_rsi > 70:
        rsi_bias = "SELL"
    else:
        rsi_bias = "BUY" if curr_rsi >= 52 else ("SELL" if curr_rsi <= 48 else "NEUTRAL")

    # 10. KSA Midday Breakout (10:00 - 11:30 KSA Opening Box)
    today_date = datetime.fromtimestamp(last["time"], tz=KSA_TZ).date()
    box_candles = []
    for c in candles:
        dt = datetime.fromtimestamp(c["time"], tz=KSA_TZ)
        if dt.date() == today_date and 600 <= (dt.hour * 60 + dt.minute) <= 690:
            box_candles.append(c)
    if box_candles:
        lon_high = round(max(c["high"] for c in box_candles), 2)
        lon_low = round(min(c["low"] for c in box_candles), 2)
        if curr_price > lon_high:
            lon_status, lon_bias = "OPEN_BOX_BREAKOUT_UP", "BUY"
        elif curr_price < lon_low:
            lon_status, lon_bias = "OPEN_BOX_BREAKDOWN", "SELL"
        else:
            lon_status, lon_bias = "INSIDE_OPEN_BOX", "NEUTRAL"
    else:
        lon_high, lon_low = round(res_level, 2), round(sup_level, 2)
        lon_status, lon_bias = "PENDING_SESSION", "NEUTRAL"

    # 11. Trendlines
    trendlines = {"support": [], "resistance": []}
    if len(swing_lows) >= 2:
        i1, t1, p1 = swing_lows[-2]
        i2, t2, p2 = swing_lows[-1]
        slope = (p2 - p1) / max(i2 - i1, 1)
        trendlines["support"] = [{"time": t1, "value": round(p1, 2)}, {"time": last["time"], "value": round(p2 + slope * ((len(candles) - 1) - i2), 2)}]
    if len(swing_highs) >= 2:
        i1, t1, p1 = swing_highs[-2]
        i2, t2, p2 = swing_highs[-1]
        slope = (p2 - p1) / max(i2 - i1, 1)
        trendlines["resistance"] = [{"time": t1, "value": round(p1, 2)}, {"time": last["time"], "value": round(p2 + slope * ((len(candles) - 1) - i2), 2)}]
    tl_bias = "NEUTRAL"
    if trendlines["support"] and curr_price > trendlines["support"][-1]["value"]:
        tl_bias = "BUY"
    if trendlines["resistance"] and curr_price < trendlines["resistance"][-1]["value"] and tl_bias == "NEUTRAL":
        tl_bias = "SELL"

    signals = [
        ("SMC", smc_bias, smc_structure),
        ("ICT", ict_bias, f"{ict_session} | {len(active_fvgs)} FVG"),
        ("FIBONACCI", fib_bias, f"50%: {fib_levels['50.0']} | 61.8%: {fib_levels['61.8']}"),
        ("ORDER_BLOCKS", ob_bias, active_obs[-1]["type"] if active_obs else "NONE"),
        ("BREAKOUTS", breakout_bias, f"{breakout_status} ({vol_ratio}x Vol)"),
        ("RSI_DIVERGENCE", rsi_bias, f"RSI {curr_rsi} | {rsi_div}"),
        ("MA_CROSSOVER", ma_bias, f"EMA9 {round(ema9[-1], 2)} / EMA21 {round(ema21[-1], 2)}"),
        ("OPEN_BOX_BREAKOUT", lon_bias, f"{lon_status} ({lon_low}-{lon_high})"),
        ("VWAP", vwap_bias, f"VWAP {curr_vwap}"),
        ("TRENDLINES", tl_bias, "ACTIVE_RAYS")
    ]
    buy_votes = sum(1 for _, b, _ in signals if b == "BUY")
    sell_votes = sum(1 for _, b, _ in signals if b == "SELL")

    if buy_votes >= 6 and buy_votes > sell_votes:
        verdict = "STRONG BUY"
    elif buy_votes > sell_votes:
        verdict = "BUY"
    elif sell_votes >= 6 and sell_votes > buy_votes:
        verdict = "STRONG SELL"
    elif sell_votes > buy_votes:
        verdict = "SELL"
    else:
        verdict = "WAIT"

    return {
        "ready": True,
        "verdict": verdict,
        "buy_votes": buy_votes,
        "sell_votes": sell_votes,
        "modules": [{"name": n, "bias": b, "detail": d} for n, b, d in signals],
        "smc": {"structure": smc_structure, "bsl": round(last_sh, 2), "ssl": round(last_sl, 2), "bias": smc_bias},
        "ict": {"killzone": ict_session, "fvgs": active_fvgs, "bias": ict_bias},
        "fibonacci": {"levels": fib_levels, "bias": fib_bias},
        "order_blocks": {"zones": active_obs, "bias": ob_bias},
        "breakouts": {"status": breakout_status, "resistance": round(res_level, 2), "support": round(sup_level, 2), "volume_ratio": vol_ratio, "bias": breakout_bias},
        "rsi_divergence": {"rsi": curr_rsi, "divergence": rsi_div, "bias": rsi_bias},
        "ma_crossover": {"ema9": round(ema9[-1], 2), "ema21": round(ema21[-1], 2), "sma50": round(sma50[-1], 2), "sma200": round(sma200[-1], 2), "event": ma_cross_event, "ema9_line": ema9_line, "ema21_line": ema21_line, "bias": ma_bias},
        "london_breakout": {"status": lon_status, "high": lon_high, "low": lon_low, "bias": lon_bias},
        "vwap": {"current": curr_vwap, "line": vwap_line, "bias": vwap_bias},
        "trendlines": trendlines
    }


@app.route("/")
def health():
    return jsonify({
        "status": "NEXUS ALPHA K (SAUDI TADAWUL) SERVER LIVE",
        "currency": "SAR",
        "stocks_indexed": len(SAUDI_STOCKS),
        "market_hours": "Sun-Thu 10:00-15:00 KSA"
    })


@app.route("/api/search")
def search_instruments():
    q = str(request.args.get("q", "")).upper().strip()
    if not q:
        return jsonify({"results": SAUDI_STOCKS[:20]})

    results = []
    for s in SAUDI_STOCKS:
        if q in s["symbol"] or q in s["name"].upper() or q in s["sector"].upper():
            results.append({**s, "exchange": "TADAWUL"})
    if not results and q.replace(".SR", "").isdigit():
        code = q.replace(".SR", "")
        results.append({"symbol": code, "name": f"Tadawul {code}", "sector": "TASI", "exchange": "TADAWUL"})
    return jsonify({"results": results[:30]})


@app.route("/api/stock")
def get_stock_quote():
    raw_sym = request.args.get("symbol", "2222").strip()
    tf = str(request.args.get("tf", "1D")).upper().strip()
    yf_sym, clean_sym = to_yf_ticker(raw_sym)

    candles = fetch_candles_yf(yf_sym, tf)
    last_open, last_high, last_low, last_close, prev_close, (two_h, two_l) = fetch_daily_2d_yf(yf_sym)

    price = last_close
    if price <= 0 and candles:
        price = candles[-1]["close"]
        last_open = candles[0]["open"]
        last_high = max(c["high"] for c in candles)
        last_low = min(c["low"] for c in candles)
        prev_close = candles[0]["open"]

    if price <= 0:
        return jsonify({"error": f"No Tadawul data found for '{clean_sym}' ({yf_sym})."}), 404

    if last_high <= 0:
        last_high = price
    if last_low <= 0:
        last_low = price
    if prev_close <= 0:
        prev_close = price
    if two_h <= 0:
        two_h = last_high
    if two_l <= 0:
        two_l = last_low

    meta = STOCK_MAP.get(clean_sym, {"symbol": clean_sym, "name": f"Tadawul {clean_sym}"})
    pro_analysis = compute_pro_analysis(candles)

    return jsonify({
        "source": "TADAWUL_YFINANCE",
        "symbol": clean_sym,
        "name": meta["name"],
        "exchange": "TADAWUL",
        "currency": "SAR",
        "price": round(price, 2),
        "open": round(last_open or price, 2),
        "high": round(last_high, 2),
        "low": round(last_low, 2),
        "prev_close": round(prev_close, 2),
        "two_day_high": round(two_h, 2),
        "two_day_low": round(two_l, 2),
        "volume": candles[-1]["volume"] if candles else 0,
        "candles": candles,
        "pro_analysis": pro_analysis
    })


@app.route("/api/ticker")
def get_top_ticker():
    cached = _cache_get("ticker", 60)
    if cached:
        return jsonify(cached)

    top_syms = ["2222", "1120", "1180", "2010", "7010", "1211", "2280", "4013", "2082", "1010"]
    trending = []
    for s in top_syms:
        yf_sym, _ = to_yf_ticker(s)
        _, _, _, lc, pc, _ = fetch_daily_2d_yf(yf_sym)
        if lc > 0:
            pct = round(((lc - pc) / pc) * 100, 2) if pc else 0
            trending.append({"symbol": s, "name": STOCK_MAP.get(s, {}).get("name", s), "price": round(lc, 2), "pct": pct})

    out = {"tasi_total": len(SAUDI_STOCKS), "indices": [], "trending": trending}
    if trending:
        _cache_set("ticker", out)
    return jsonify(out)


@app.route("/api/smart-layers")
def api_smart_layers():
    raw_sym = str(request.args.get("symbol", "")).strip()
    if not raw_sym:
        return jsonify({"error": "symbol required"}), 400
    yf_sym, clean_sym = to_yf_ticker(raw_sym)
    ck = f"sl:{clean_sym}"
    cached = _cache_get(ck, 1800)
    if cached:
        return jsonify(cached)

    fundamentals = {"status": "WAIT", "label": "NO DATA", "detail": "Fundamentals unavailable", "score": 0}
    news = {"status": "PASS", "label": "CLEAR", "detail": "No event alerts", "headlines": []}

    try:
        tk = yf.Ticker(yf_sym)
        info = tk.info or {}
        roe = info.get("returnOnEquity")
        de = info.get("debtToEquity")
        pm = info.get("profitMargins")
        rg = info.get("revenueGrowth")

        if any(x is not None for x in (roe, de, pm, rg)):
            score = 0
            parts = []
            if roe is not None:
                roe_p = round(roe * 100, 1)
                parts.append(f"ROE {roe_p}%")
                if roe_p >= 12:
                    score += 1
            if de is not None:
                de_r = round(de, 1)
                parts.append(f"D/E {de_r}")
                if de_r <= 100:
                    score += 1
            if pm is not None:
                pm_p = round(pm * 100, 1)
                parts.append(f"PM {pm_p}%")
                if pm_p >= 8:
                    score += 1
            if rg is not None:
                rg_p = round(rg * 100, 1)
                parts.append(f"Rev {rg_p}%")
                if rg_p >= 5:
                    score += 1

            status = "PASS" if score >= 2 else "RISK"
            label = "STRONG" if score >= 3 else ("OK" if score == 2 else "WEAK")
            fundamentals = {"status": status, "label": label, "detail": " • ".join(parts), "score": score}

        raw_news = tk.news or []
        headlines = []
        for item in raw_news[:3]:
            title = item.get("title") or (item.get("content") or {}).get("title")
            if title:
                headlines.append(str(title))
        if headlines:
            news = {"status": "PASS", "label": "CLEAR", "detail": f"{len(headlines)} recent headline(s)", "headlines": headlines}
    except Exception:
        pass

    payload = {"symbol": clean_sym, "fundamentals": fundamentals, "news": news}
    _cache_set(ck, payload)
    return jsonify(payload)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

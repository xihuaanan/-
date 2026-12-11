import time
import requests
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

SPOT_BASES = ["https://data-api.binance.vision", "https://api.binance.com"]
FUTURES_BASE = "https://fapi.binance.com"
CG_BASE = "https://open-api-v4.coinglass.com"

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "AltcoinHunterV1/1.0"})

MAJORS = {"BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "USDCUSDT", "FDUSDUSDT", "TUSDUSDT"}
LEVERAGED_ENDINGS = ("UPUSDT", "DOWNUSDT", "BULLUSDT", "BEARUSDT")


def request_json(url, params=None, headers=None, timeout=12):
    last_error = None
    for base in [None]:
        try:
            r = SESSION.get(url, params=params, headers=headers, timeout=timeout)
            if r.status_code == 429:
                raise RuntimeError("接口限流（429），请稍后再试。")
            r.raise_for_status()
            body = r.json()
            if isinstance(body, dict) and body.get("code") not in (None, 0, "0"):
                raise RuntimeError(str(body.get("msg", body)))
            return body
        except Exception as exc:
            last_error = exc
    raise RuntimeError(str(last_error))


def spot_get(path, params=None):
    errors = []
    for base in SPOT_BASES:
        try:
            return request_json(base + path, params=params)
        except Exception as e:
            errors.append(str(e))
    raise RuntimeError("；".join(errors))


def eligible_symbols():
    info = spot_get("/api/v3/exchangeInfo")
    allowed = {
        x["symbol"] for x in info.get("symbols", [])
        if x.get("status") == "TRADING"
        and x.get("quoteAsset") == "USDT"
        and x.get("isSpotTradingAllowed", True)
    }
    return allowed


def _safe_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _deep_one(symbol):
    try:
        klines = spot_get("/api/v3/klines", {"symbol": symbol, "interval": "1h", "limit": 25})
        if len(klines) < 10:
            return symbol, None
        frame = pd.DataFrame(klines, columns=[
            "open_time","open","high","low","close","volume","close_time",
            "quote_volume","trades","taker_buy_base","taker_buy_quote","ignore"
        ])
        for c in ["open","high","low","close","volume","quote_volume","taker_buy_quote"]:
            frame[c] = pd.to_numeric(frame[c], errors="coerce")
        closed = frame.iloc[:-1].copy()
        if len(closed) < 8:
            return symbol, None
        last = closed.iloc[-1]
        prior = closed.iloc[-8:-1]
        avg_vol = prior["quote_volume"].mean()
        vol_ratio = float(last["quote_volume"] / avg_vol) if avg_vol and avg_vol > 0 else 0
        buy_ratio = float(last["taker_buy_quote"] / last["quote_volume"]) if last["quote_volume"] else 0.5
        recent = closed.tail(6)
        range_pct = ((recent["high"].max() - recent["low"].min()) / recent["close"].iloc[-1] * 100
                     if recent["close"].iloc[-1] else 0)
        six_change = ((recent["close"].iloc[-1] / recent["close"].iloc[0]) - 1) * 100
        breakout = float(last["close"] > closed.iloc[-7:-1]["high"].max())
        return symbol, {
            "volume_ratio": round(vol_ratio, 2),
            "buy_ratio": round(buy_ratio, 3),
            "range_pct": round(float(range_pct), 2),
            "six_hour_change": round(float(six_change), 2),
            "breakout": breakout,
            "last_close": float(last["close"]),
            "last_quote_volume": float(last["quote_volume"]),
            "candle_time": int(last["open_time"])
        }
    except Exception:
        return symbol, None


def _futures_metrics(symbol):
    try:
        body = request_json(FUTURES_BASE + "/fapi/v1/openInterest", {"symbol": symbol})
        oi = _safe_float(body.get("openInterest"))
        funding = request_json(FUTURES_BASE + "/fapi/v1/fundingRate", {"symbol": symbol, "limit": 2})
        fr = _safe_float(funding[-1].get("fundingRate")) if funding else 0
        return {"oi": oi, "funding_rate": fr, "oi_change_pct": None}
    except Exception:
        return {"oi": None, "funding_rate": None, "oi_change_pct": None}


def scan_binance_universe(deep_n=60, min_quote_vol=300000, include_major=False):
    symbols = eligible_symbols()
    tickers = spot_get("/api/v3/ticker/24hr")
    rows = []
    for t in tickers:
        sym = t.get("symbol", "")
        if sym not in symbols:
            continue
        if not include_major and sym in MAJORS:
            continue
        if sym.endswith(LEVERAGED_ENDINGS):
            continue
        quote_vol = _safe_float(t.get("quoteVolume"))
        if quote_vol < min_quote_vol:
            continue
        rows.append({
            "symbol": sym,
            "price": _safe_float(t.get("lastPrice")),
            "price_change_pct": _safe_float(t.get("priceChangePercent")),
            "quote_volume": quote_vol,
            "high_24h": _safe_float(t.get("highPrice")),
            "low_24h": _safe_float(t.get("lowPrice")),
            "first_pass_score": min(100, abs(_safe_float(t.get("priceChangePercent"))) * 1.5
                                    + max(0, quote_vol / 1_000_000) ** 0.5 * 5)
        })
    if not rows:
        return {"data": pd.DataFrame(), "universe_count": len(symbols), "warning": "没有交易对达到成交额门槛。"}

    universe_df = pd.DataFrame(rows)
    # 深度分析对象兼顾成交额与当日异动，第一轮仍覆盖全量符合条件交易对。
    universe_df = universe_df.sort_values("first_pass_score", ascending=False).head(int(deep_n))
    selected = universe_df["symbol"].tolist()
    details = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(_deep_one, s): s for s in selected}
        for fut in as_completed(futures):
            sym, detail = fut.result()
            if detail:
                details[sym] = detail

    out = []
    for _, row in universe_df.iterrows():
        sym = row["symbol"]
        d = details.get(sym, {})
        volume_ratio = d.get("volume_ratio", 0)
        buy_ratio = d.get("buy_ratio", 0.5)
        range_pct = d.get("range_pct", 0)
        six_change = d.get("six_hour_change", 0)
        breakout = d.get("breakout", 0)

        acc = 0
        pump = 0
        dist = 0
        reasons = []
        if volume_ratio >= 1.5:
            acc += 18; pump += 18; reasons.append("1小时成交量高于近期均值")
        if buy_ratio >= 0.56:
            acc += 20; pump += 18; reasons.append("主动买入占比偏高")
        elif buy_ratio <= 0.44:
            dist += 22; reasons.append("主动卖出占比偏高")
        if abs(six_change) <= 2.0 and volume_ratio >= 1.3:
            acc += 20; reasons.append("放量但近6小时价格窄幅波动")
        if breakout:
            pump += 28; reasons.append("收盘价突破近6根已完成K线高点")
        if six_change >= 3 and volume_ratio >= 1.5 and buy_ratio >= 0.53:
            pump += 18
        if six_change < 0 and volume_ratio >= 1.5 and buy_ratio < 0.48:
            dist += 25; reasons.append("放量下跌且卖方主动性较强")
        if abs(row["price_change_pct"]) < 3 and row["quote_volume"] > 2_000_000:
            acc += 8
        if row["price_change_pct"] > 15 and buy_ratio < 0.48:
            dist += 25; reasons.append("日内大涨但主动买盘跟不上")
        # 不在全市场循环里逐币请求合约接口，避免数百次请求拖慢扫描或触发限流。
        # 合约数据在用户打开单币详情时再按需查询。
        out.append({
            **row.to_dict(),
            "volume_ratio": volume_ratio,
            "buy_ratio": buy_ratio,
            "range_pct": range_pct,
            "six_hour_change": six_change,
            "oi": None,
            "funding_rate": None,
            "oi_change_pct": None,
            "accumulation_score": min(100, acc),
            "pump_score": min(100, pump),
            "distribution_score": min(100, dist),
            "reasons": "；".join(reasons) if reasons else "暂无明显异常"
        })
    result = pd.DataFrame(out)
    warning = "深度分析仅覆盖排名靠前的交易对；第一轮行情初筛覆盖全部符合条件的 USDT 现货对。部分币没有对应 Binance 合约，OI/资金费率会为空。"
    return {"data": result, "universe_count": len(rows), "warning": warning}


def analyze_coin(symbol):
    sym, d = _deep_one(symbol)
    if not d:
        return None
    tickers = spot_get("/api/v3/ticker/24hr", {"symbol": symbol})
    return {
        "price": _safe_float(tickers.get("lastPrice")),
        "change_pct": _safe_float(tickers.get("priceChangePercent")),
        "quote_volume": _safe_float(tickers.get("quoteVolume")),
        "volume_ratio": d["volume_ratio"],
        "futures": _futures_metrics(symbol),
        "reasons": [
            f"主动买入占比约 {d['buy_ratio']:.1%}",
            f"近6小时涨跌 {d['six_hour_change']:.2f}%",
            f"近6小时振幅 {d['range_pct']:.2f}%"
        ],
        "candles": [{
            "指标": "1小时成交量倍数", "数值": d["volume_ratio"]},
            {"指标": "主动买入占比", "数值": d["buy_ratio"]},
            {"指标": "近6小时涨跌%", "数值": d["six_hour_change"]},
            {"指标": "近6小时振幅%", "数值": d["range_pct"]},
            {"指标": "是否突破近6根K线高点", "数值": "是" if d["breakout"] else "否"}
        ]
    }


def get_coinglass_detail(coin, api_key, interval="4h"):
    headers = {"CG-API-KEY": api_key, "accept": "application/json"}
    items = {}
    errors = []
    endpoints = [
        ("全市场合约 OI", "/api/futures/open-interest/aggregated-history",
         {"symbol": coin, "interval": interval, "limit": 12}),
        ("全市场资金费率", "/api/futures/funding-rate/history",
         {"symbol": coin, "interval": interval, "limit": 12}),
        ("全市场账户多空比", "/api/futures/global-long-short-account-ratio/history",
         {"exchange": "Binance", "symbol": coin + "USDT", "interval": interval, "limit": 12}),
        ("全市场清算历史（币种聚合）", "/api/futures/liquidation/aggregated-history",
         {"symbol": coin, "interval": interval, "limit": 12})
    ]
    for title, path, params in endpoints:
        try:
            body = request_json(CG_BASE + path, params=params, headers=headers, timeout=15)
            data = body.get("data", []) if isinstance(body, dict) else body
            items[title] = data if isinstance(data, list) else []
        except Exception as e:
            errors.append(f"{title}：{e}")
            items[title] = []
        time.sleep(0.25)
    return {"items": items, "error": "；".join(errors) if errors else None}

import streamlit as st
import pandas as pd
from datetime import datetime, timezone, timedelta
from scanner import scan_binance_universe, analyze_coin, get_coinglass_detail

st.set_page_config(page_title="山寨币异动雷达 V1", page_icon="📡", layout="wide")

st.title("📡 山寨币异动雷达 V1")
st.caption("扫描 Binance 全部 USDT 现货交易对｜现货结构 + 合约数据 + CoinGlass 辅助验证")

with st.sidebar:
    st.header("扫描设置")
    deep_n = st.slider("深度分析数量", min_value=20, max_value=150, value=60, step=10,
                       help="所有符合条件的 USDT 现货交易对都会先做全市场初筛；K线深度分析只对排名靠前的币执行，以控制接口请求。")
    min_quote_vol = st.number_input("24小时最低成交额（USDT）", min_value=0, value=300000, step=100000)
    include_major = st.checkbox("包含 BTC / ETH / BNB 等主流币", value=False)
    st.divider()
    st.subheader("CoinGlass（可选增强）")
    cg_key = st.text_input("CoinGlass API Key", type="password",
                           help="密钥只在本次应用会话中使用，不要发给任何人。")
    cg_interval = st.selectbox("CoinGlass 数据周期", ["4h", "1d", "1h", "30m"], index=0,
                               help="Hobbyist 及以上通常支持 4h；1h/30m 需要更高等级，具体以你的套餐权限为准。")
    st.caption("CoinGlass API 需要单独订阅并提供 API Key。没有 Key 时，系统仍可用 Binance 数据运行。")
    st.divider()
    st.caption("数据时间按 UTC+8 显示。评分是筛选线索，不代表确定吸筹或庄家行为。")

col1, col2 = st.columns([1, 4])
with col1:
    run_scan = st.button("🚀 开始全市场扫描", type="primary", use_container_width=True)
with col2:
    st.info("点击后才开始请求行情；打开页面不会自动扫描。首次扫描可能需要几十秒。")

if "scan_result" not in st.session_state:
    st.session_state.scan_result = None
if "scan_time" not in st.session_state:
    st.session_state.scan_time = None

if run_scan:
    with st.spinner("正在读取 Binance 全部 USDT 现货交易对并分析……"):
        try:
            result = scan_binance_universe(
                deep_n=int(deep_n),
                min_quote_vol=float(min_quote_vol),
                include_major=include_major
            )
            st.session_state.scan_result = result
            st.session_state.scan_time = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
        except Exception as e:
            st.error(f"扫描失败：{e}")

result = st.session_state.scan_result
if result:
    df = result["data"]
    st.success(f"扫描完成：全市场初筛 {result['universe_count']} 个交易对；深度分析 {len(df)} 个。")
    st.caption(f"扫描时间（北京时间）：{st.session_state.scan_time}｜未能深度分析的交易对仍参与了第一轮全市场筛选。")

    if result.get("warning"):
        st.warning(result["warning"])

    tabs = st.tabs(["潜在吸筹", "拉升 / 突破", "出货风险", "全部结果", "单币分析"])

    def show_table(frame, key):
        if frame.empty:
            st.info("当前扫描没有达到筛选条件的币。")
            return
        display_cols = ["symbol", "price_change_pct", "quote_volume", "accumulation_score",
                        "pump_score", "distribution_score", "volume_ratio", "buy_ratio", "oi_change_pct", "reasons"]
        view = frame[[c for c in display_cols if c in frame.columns]].copy()
        view = view.rename(columns={
            "symbol":"交易对", "price_change_pct":"24h涨跌%", "quote_volume":"24h成交额USDT",
            "accumulation_score":"吸筹线索分", "pump_score":"拉升线索分",
            "distribution_score":"出货风险分", "volume_ratio":"量能倍数",
            "buy_ratio":"主动买入占比", "oi_change_pct":"OI变化%", "reasons":"信号说明"
        })
        st.dataframe(view, use_container_width=True, hide_index=True, height=420)

    with tabs[0]:
        show_table(df.sort_values("accumulation_score", ascending=False).query("accumulation_score >= 35"), "acc")
    with tabs[1]:
        show_table(df.sort_values("pump_score", ascending=False).query("pump_score >= 35"), "pump")
    with tabs[2]:
        show_table(df.sort_values("distribution_score", ascending=False).query("distribution_score >= 35"), "dist")
    with tabs[3]:
        show_table(df.sort_values("quote_volume", ascending=False), "all")
    with tabs[4]:
        symbols = sorted(df["symbol"].dropna().unique().tolist())
        if symbols:
            chosen = st.selectbox("选择交易对", symbols)
            detail = analyze_coin(chosen)
            if detail:
                a, b, c, d = st.columns(4)
                a.metric("最新价格", f"{detail.get('price', 0):.8g}")
                b.metric("24h涨跌", f"{detail.get('change_pct', 0):.2f}%")
                c.metric("24h成交额", f"{detail.get('quote_volume', 0):,.0f} USDT")
                d.metric("1h量能倍数", f"{detail.get('volume_ratio', 0):.2f}x")
                st.write("**现货观察：**", "；".join(detail.get("reasons", [])) or "暂无明显异常")
                fut = detail.get("futures", {})
                st.write("**Binance 合约补充：**",
                         f"当前 OI：{fut.get('oi') if fut.get('oi') is not None else '无对应合约/暂不可用'}；"
                         f"最新资金费率：{fut.get('funding_rate') if fut.get('funding_rate') is not None else '暂不可用'}")
                st.caption("这里读取的是当前 OI，不是 OI 历史变化；不要把它当作 OI 增幅。")
                st.dataframe(pd.DataFrame(detail.get("candles", [])), use_container_width=True, hide_index=True)

                st.markdown("#### CoinGlass 跨交易所合约验证")
                if cg_key:
                    if st.button("查询该币 CoinGlass 数据"):
                        with st.spinner("正在请求 CoinGlass……"):
                            cg = get_coinglass_detail(chosen.replace("USDT", ""), cg_key, cg_interval)
                        if cg.get("error"):
                            st.warning(cg["error"])
                        else:
                            for title, payload in cg.get("items", {}).items():
                                st.markdown(f"**{title}**")
                                if payload:
                                    st.dataframe(pd.DataFrame(payload), use_container_width=True, hide_index=True)
                                else:
                                    st.caption("该接口暂未返回数据。")
                else:
                    st.info("填入 CoinGlass API Key 后，点击按钮即可查询该币的跨交易所 OI、资金费率、多空比及清算数据。")
        else:
            st.info("当前没有可供单币分析的交易对。")
else:
    st.markdown("""
    ### 这个版本会做什么
    - **全市场初筛：** 获取 Binance 所有可交易 USDT 现货对的 24 小时行情，不只盯前 100 名。
    - **深度分析：** 对成交额和异动排名靠前的币读取 1 小时 K 线，分析量能、主动买卖和价格结构。
    - **合约验证：** 对选中的币按需读取 Binance 合约 OI、资金费率等；有 CoinGlass Key 时，再补充跨交易所数据。
    - **三类提醒：** 潜在吸筹、拉升/突破、出货风险。

    **注意：** 这不是自动识别庄家的工具。成交量、OI、清算和多空比都只能提供概率线索，必须结合价格行为判断。
    """)

import streamlit as st

st.set_page_config(page_title="Streamlit 启动测试", layout="centered")

st.title("测试成功")
st.success("Streamlit 页面已经正常加载。")
st.write("如果你能看到这段文字，说明基础页面渲染正常。")
st.caption("这是临时诊断页面，不包含 Binance 或 CoinGlass 请求。")

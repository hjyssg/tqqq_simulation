"""
QQQ（纳斯达克100 ETF） vs BRK-B（伯克希尔哈撒韦 B 类股）过去 10 年表现对比

数据来源：data/QQQ.csv、data/BRK-B.csv（由 scripts/yfinance_download.py 下载）
收益率口径：优先使用复权价（Adj Close，含分红再投资的总回报），缺失时退回 Close

输出：
1) 终端打印核心指标对比表（累计收益、CAGR、波动率、Sharpe、Sortino、最大回撤等）
2) 终端打印逐年收益对比表
3) reports/qqq_vs_brk/10y.png：三连图（累计净值 / 回撤 / 年度收益柱状图）
4) reports/qqq_vs_brk/yearly_returns.csv：逐年收益明细
"""
import os
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")  # 无界面环境下也能出图
import matplotlib.pyplot as plt

script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.dirname(script_dir))  # 将 _util.py 所在目录加入系统路径
import _util

TICKERS = ["QQQ", "BRK-B"]
YEARS = 10
TRADING_DAYS = 252
INITIAL_INVESTMENT = 10000  # 初始投资金额（美元）


def load_price_series(ticker):
    """读取单只标的的日收盘价序列（优先复权价），返回 (Series, 使用的列名)"""
    df = _util.load_csv_as_dataframe(ticker + ".csv")
    df["Date"] = pd.to_datetime(df["Date"]).dt.tz_localize(None)
    df = df.set_index("Date").sort_index()

    price_col = "Adj Close"
    if price_col not in df.columns or pd.to_numeric(df[price_col], errors="coerce").notna().sum() == 0:
        price_col = "Close"
    series = pd.to_numeric(df[price_col], errors="coerce").dropna()
    return series.rename(ticker), price_col


def max_drawdown_info(series):
    """返回 (最大回撤, 峰值日, 谷底日, 最长水下交易日数, 最长水下结束日)"""
    drawdown = series / series.cummax() - 1
    trough = drawdown.idxmin()
    peak = series.loc[:trough].idxmax()

    # 最长水下（未回到前高）的连续交易日
    longest, current, longest_end = 0, 0, None
    for date, value in drawdown.items():
        if value < 0:
            current += 1
            if current > longest:
                longest, longest_end = current, date
        else:
            current = 0
    return drawdown.min(), peak, trough, longest, longest_end


def perf_stats(series):
    """计算单个序列在给定区间内的核心绩效指标"""
    daily = series.pct_change().dropna()
    years = (series.index[-1] - series.index[0]).days / 365.25
    total_return = series.iloc[-1] / series.iloc[0] - 1
    cagr = (series.iloc[-1] / series.iloc[0]) ** (1 / years) - 1

    annual_vol = daily.std() * np.sqrt(TRADING_DAYS)
    downside_vol = daily[daily < 0].std() * np.sqrt(TRADING_DAYS)
    sharpe = daily.mean() * TRADING_DAYS / annual_vol if annual_vol else np.nan
    sortino = daily.mean() * TRADING_DAYS / downside_vol if downside_vol else np.nan

    maxdd, peak, trough, longest_underwater, longest_end = max_drawdown_info(series)

    return {
        "start_date": series.index[0],
        "end_date": series.index[-1],
        "start_price": series.iloc[0],
        "end_price": series.iloc[-1],
        "total_return": total_return,
        "cagr": cagr,
        "final_value": INITIAL_INVESTMENT * (1 + total_return),
        "annual_vol": annual_vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown": maxdd,
        "dd_peak": peak,
        "dd_trough": trough,
        "dd_underwater_days": longest_underwater,
        "dd_underwater_end": longest_end,
        "best_day": daily.max(),
        "worst_day": daily.min(),
        "up_day_ratio": (daily > 0).mean(),
        "daily": daily,
    }


def yearly_returns(series):
    """按自然年计算年度收益（首年从区间起点算起）"""
    year_end = series.groupby(series.index.year).last()
    ret = year_end.pct_change()
    ret.iloc[0] = year_end.iloc[0] / series.iloc[0] - 1
    ret.index.name = "Year"
    return ret


def fmt_pct(x, digits=2):
    return f"{x * 100:.{digits}f}%"


# ---------------------------------------------------------------------------
# 1. 读取数据并对齐到最近 10 年
# ---------------------------------------------------------------------------
prices = {}
for ticker in TICKERS:
    series, col = load_price_series(ticker)
    prices[ticker] = series
    print(f"{ticker:>6}: 价格列={col}, 全量数据 {series.index.min().date()} ~ {series.index.max().date()}")

end_date = min(s.index.max() for s in prices.values())
start_date = end_date - pd.DateOffset(years=YEARS)

df = pd.concat([s[s.index >= start_date] for s in prices.values()], axis=1, join="inner").dropna()
print(f"\n对比区间: {df.index[0].date()} ~ {df.index[-1].date()}"
      f"（约 {(df.index[-1] - df.index[0]).days / 365.25:.2f} 年，{len(df)} 个共同交易日）\n")

stats = {t: perf_stats(df[t]) for t in TICKERS}

# ---------------------------------------------------------------------------
# 2. 核心指标对比表
# ---------------------------------------------------------------------------
rows = [
    ("起始价", lambda s: f"{s['start_price']:.2f}"),
    ("期末价", lambda s: f"{s['end_price']:.2f}"),
    (f"{INITIAL_INVESTMENT:,.0f} 美元变为", lambda s: f"{s['final_value']:,.0f}"),
    ("累计总收益", lambda s: fmt_pct(s["total_return"])),
    ("年化收益 CAGR", lambda s: fmt_pct(s["cagr"])),
    ("年化波动率", lambda s: fmt_pct(s["annual_vol"])),
    ("Sharpe (rf=0)", lambda s: f"{s['sharpe']:.2f}"),
    ("Sortino (rf=0)", lambda s: f"{s['sortino']:.2f}"),
    ("最大回撤", lambda s: fmt_pct(s["max_drawdown"])),
    ("最大回撤区间", lambda s: f"{s['dd_peak'].date()} → {s['dd_trough'].date()}"),
    ("最长水下交易日", lambda s: f"{s['dd_underwater_days']} 天至 {s['dd_underwater_end'].date()}"),
    ("最佳单日", lambda s: fmt_pct(s["best_day"])),
    ("最差单日", lambda s: fmt_pct(s["worst_day"])),
    ("上涨交易日占比", lambda s: fmt_pct(s["up_day_ratio"], 1)),
]

print("=" * 66)
print(f"{'指标':<18}{'QQQ':>24}{'BRK-B':>24}")
print("-" * 66)
for label, fn in rows:
    print(f"{label:<18}{fn(stats['QQQ']):>24}{fn(stats['BRK-B']):>24}")
print("=" * 66)

excess_cagr = stats["QQQ"]["cagr"] - stats["BRK-B"]["cagr"]
print(f"年化收益差 (QQQ - BRK-B): {fmt_pct(excess_cagr)}")
print(f"{YEARS} 年后资产倍数: QQQ {stats['QQQ']['final_value'] / INITIAL_INVESTMENT:.2f}x"
      f" vs BRK-B {stats['BRK-B']['final_value'] / INITIAL_INVESTMENT:.2f}x")

# 相关性
daily_ret = pd.DataFrame({t: stats[t]["daily"] for t in TICKERS}).dropna()
monthly_ret = df.resample("ME").last().pct_change().dropna()
print(f"日收益相关系数: {daily_ret.corr().iloc[0, 1]:.3f}"
      f" | 月收益相关系数: {monthly_ret.corr().iloc[0, 1]:.3f}")

# 滚动 12 个月窗口中 QQQ 跑赢 BRK-B 的比例
rolling_1y = df.pct_change(TRADING_DAYS).dropna()
win_ratio = (rolling_1y["QQQ"] > rolling_1y["BRK-B"]).mean()
print(f"滚动 1 年窗口中 QQQ 跑赢 BRK-B 的比例: {fmt_pct(win_ratio, 1)}")

# ---------------------------------------------------------------------------
# 3. 年度收益对比
# ---------------------------------------------------------------------------
yearly = pd.DataFrame({t: yearly_returns(df[t]) for t in TICKERS})
yearly["QQQ - BRK-B"] = yearly["QQQ"] - yearly["BRK-B"]

print("\n逐年收益对比:")
header = f"{'年份':<8}{'QQQ':>12}{'BRK-B':>12}{'差值(QQQ-BRK)':>18}"
print(header)
print("-" * 52)
for year, row in yearly.iterrows():
    print(f"{year:<8}{fmt_pct(row['QQQ']):>12}{fmt_pct(row['BRK-B']):>12}{fmt_pct(row['QQQ - BRK-B']):>18}")
print(f"\nQQQ 胜出年份数: {(yearly['QQQ'] > yearly['BRK-B']).sum()} / {len(yearly)}")
print(f"注：{yearly.index[0]} 年仅包含 {df.index[0].month} 月起的区间，"
      f"{yearly.index[-1]} 年截至 {df.index[-1].date()}（未满整年）")

# ---------------------------------------------------------------------------
# 4. 保存 CSV 与图表
# ---------------------------------------------------------------------------
output_dir = os.path.abspath(os.path.join(script_dir, "../../reports/qqq_vs_brk"))
os.makedirs(output_dir, exist_ok=True)

csv_path = os.path.join(output_dir, "yearly_returns.csv")
yearly.to_csv(csv_path, float_format="%.6f")
print("\n逐年收益已保存到", csv_path)

_util.init_plotting()
# init_plotting 里的 seaborn style 会覆盖字体设置，这里再补一次以保证中文正常显示
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

fig, axes = plt.subplots(3, 1, figsize=(14, 14), gridspec_kw={"height_ratios": [3, 1.4, 1.6]})

# (1) 累计净值
nav = df / df.iloc[0]
ax = axes[0]
for ticker in TICKERS:
    ax.plot(nav.index, nav[ticker], label=f"{ticker}  {nav[ticker].iloc[-1]:.2f}x", linewidth=1.6)
ax.set_yscale("log")
ax.set_title(f"QQQ vs BRK-B：过去 {YEARS} 年累计净值（起点=1，对数坐标，含分红再投资）")
ax.set_ylabel("累计净值（对数）")
ax.legend(loc="upper left")
ax.grid(True, alpha=0.4)

# (2) 回撤
ax = axes[1]
for ticker in TICKERS:
    dd = df[ticker] / df[ticker].cummax() - 1
    ax.plot(dd.index, dd * 100, label=ticker, linewidth=1.2)
    ax.fill_between(dd.index, dd * 100, 0, alpha=0.12)
ax.set_title("回撤对比（%）")
ax.set_ylabel("回撤 (%)")
ax.legend(loc="lower left")
ax.grid(True, alpha=0.4)

# (3) 年度收益柱状图
ax = axes[2]
x = np.arange(len(yearly))
width = 0.38
ax.bar(x - width / 2, yearly["QQQ"] * 100, width, label="QQQ")
ax.bar(x + width / 2, yearly["BRK-B"] * 100, width, label="BRK-B")
ax.set_xticks(x)
ax.set_xticklabels([str(y) for y in yearly.index])
ax.axhline(0, color="black", linewidth=0.8)
ax.set_title("逐年收益对比（%）")
ax.set_ylabel("年度收益 (%)")
ax.legend()
ax.grid(True, axis="y", alpha=0.4)

fig.tight_layout()
png_path = os.path.join(output_dir, f"{YEARS}y.png")
fig.savefig(png_path, dpi=130)
plt.close(fig)
print("图表已保存到", png_path)



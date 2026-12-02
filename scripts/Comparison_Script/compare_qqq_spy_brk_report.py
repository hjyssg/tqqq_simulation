# -*- coding: utf-8 -*-
"""
QQQ / SPY / BRK-B 长期表现报告（过去 30 年 + 过去 20 年）

数据来源：data/ 下的日线数据（data/QQQ.csv、data/SPY.csv、data/BRK-B.csv、data/^NDX.csv）
         由 scripts/yfinance_download.py 下载/更新；收益口径为 Adj Close（含分红再投资）。

关于 30 年窗口：
    QQQ ETF 于 1999-03-10 才上市，不存在完整的 30 年历史；
    因此 30 年窗口中的 QQQ 用 ^NDX（纳斯达克100 价格指数，1985 年起）代理，
    指数不含分红，长期年化相对 QQQ 约低估 0.4~0.5 个百分点（报告中已标注）。

输出：reports/qqq_spy_brk/report.html（自包含，图表以 base64 内嵌）
"""
import base64
import io
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")  # 无界面环境下也能出图
import matplotlib.pyplot as plt

script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.dirname(script_dir))  # 加入 _util.py 所在目录
import _util

DATA_DIR = os.path.abspath(os.path.join(script_dir, "../../data"))
OUTPUT_DIR = os.path.abspath(os.path.join(script_dir, "../../reports/qqq_spy_brk"))

TRADING_DAYS = 252
INITIAL_INVESTMENT = 10000

# 标的定义：key -> (文件名, 显示名, 说明)
TICKERS = {
    "QQQ": ("QQQ.csv", "QQQ", "纳斯达克100 ETF，含分红再投资"),
    "SPY": ("SPY.csv", "SPY", "标普500 ETF，含分红再投资"),
    "BRK-B": ("BRK-B.csv", "BRK-B", "伯克希尔·哈撒韦 B 类股，不分红"),
    "NDX": ("^NDX.csv", "^NDX", "纳斯达克100 价格指数，不含分红"),
}

# 两个分析窗口：years=窗口长度，mapping=该窗口内实际使用的数据序列
WINDOWS = [
    {
        "label": "过去 30 年",
        "years": 30,
        "mapping": {"QQQ": "NDX", "SPY": "SPY", "BRK-B": "BRK-B"},
        "note": "QQQ 用 ^NDX 纳斯达克100 价格指数代理（QQQ ETF 1999-03-10 才上市）；"
                "^NDX 不含分红，长期年化比真实 QQQ 低约 0.4~0.5 个百分点。",
    },
    {
        "label": "过去 20 年",
        "years": 20,
        "mapping": {"QQQ": "QQQ", "SPY": "SPY", "BRK-B": "BRK-B"},
        "note": "三个标的均为真实可交易标的，收益率含分红再投资（BRK-B 不分红）。",
    },
]

COLORS = {"QQQ": "#1f77b4", "SPY": "#2ca02c", "BRK-B": "#ff7f0e"}


def color_of(label):
    """按标的名取颜色（兼容 'QQQ（NDX 代理）' 这类显示名）"""
    if label.startswith("QQQ"):
        return COLORS["QQQ"]
    if label.startswith("SPY"):
        return COLORS["SPY"]
    return COLORS["BRK-B"]


# ---------------------------------------------------------------------------
# 数据加载与指标计算
# ---------------------------------------------------------------------------
def load_price_series(ticker):
    """读取单个标的的日收盘价（优先 Adj Close），返回 Series"""
    filename = TICKERS[ticker][0]
    df = _util.load_csv_as_dataframe(filename)
    df["Date"] = pd.to_datetime(df["Date"]).dt.tz_localize(None)
    df = df.set_index("Date").sort_index()

    col = "Adj Close"
    if col not in df.columns or pd.to_numeric(df[col], errors="coerce").notna().sum() == 0:
        col = "Close"
    series = pd.to_numeric(df[col], errors="coerce").dropna()
    series = series[~series.index.duplicated(keep="last")]
    return series.rename(ticker)


def yearly_returns(series):
    """按自然年计算年度收益（首年从区间起点算起，末年可能未满整年）"""
    year_end = series.groupby(series.index.year).last()
    ret = year_end.pct_change()
    ret.iloc[0] = year_end.iloc[0] / series.iloc[0] - 1
    return ret


def compute_metrics(series):
    """核心绩效指标"""
    daily = series.pct_change().dropna()
    years = (series.index[-1] - series.index[0]).days / 365.25
    total_return = series.iloc[-1] / series.iloc[0] - 1
    cagr = (1 + total_return) ** (1 / years) - 1
    annual_vol = daily.std() * np.sqrt(TRADING_DAYS)
    downside = daily[daily < 0].std() * np.sqrt(TRADING_DAYS)
    sharpe = daily.mean() * TRADING_DAYS / annual_vol if annual_vol else np.nan
    sortino = daily.mean() * TRADING_DAYS / downside if downside else np.nan

    drawdown = series / series.cummax() - 1
    trough = drawdown.idxmin()
    peak = series.loc[:trough].idxmax()
    longest, current, longest_end = 0, 0, None
    for date, value in drawdown.items():
        if value < 0:
            current += 1
            if current > longest:
                longest, longest_end = current, date
        else:
            current = 0

    year_ret = yearly_returns(series)
    return {
        "start": series.index[0],
        "end": series.index[-1],
        "years": years,
        "start_price": series.iloc[0],
        "end_price": series.iloc[-1],
        "total_return": total_return,
        "cagr": cagr,
        "final_value": INITIAL_INVESTMENT * (1 + total_return),
        "annual_vol": annual_vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown": drawdown.min(),
        "dd_peak": peak,
        "dd_trough": trough,
        "underwater_days": longest,
        "underwater_end": longest_end,
        "best_year": year_ret.max(),
        "best_year_label": int(year_ret.idxmax()),
        "worst_year": year_ret.min(),
        "worst_year_label": int(year_ret.idxmin()),
        "up_year_ratio": (year_ret > 0).mean(),
        "daily": daily,
        "yearly": year_ret,
    }


def slice_window(series, end_date, years):
    """截取以 end_date 为终点、长度为 years 年的区间"""
    start = end_date - pd.DateOffset(years=years)
    return series.loc[start:]


# ---------------------------------------------------------------------------
# 绘图（转为 base64 内嵌到 HTML）
# ---------------------------------------------------------------------------
def apply_font():
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False


def fig_to_base64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("ascii")


def plot_nav(data):
    """累计净值曲线（对数坐标，起点=1）"""
    fig, ax = plt.subplots(figsize=(11, 5.2))
    for name, series in data.items():
        nav = series / series.iloc[0]
        ax.plot(nav.index, nav, label=f"{name}  {nav.iloc[-1]:.2f}x（CAGR {((nav.iloc[-1]) ** (1 / ((nav.index[-1] - nav.index[0]).days / 365.25)) - 1) * 100:.2f}%）",
                color=color_of(name), linewidth=1.7)
    ax.set_yscale("log")
    ax.set_title("累计净值（起点=1，对数坐标）")
    ax.set_ylabel("累计净值（对数）")
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(True, alpha=0.35)
    return fig_to_base64(fig)


def plot_drawdown(data):
    """回撤曲线"""
    fig, ax = plt.subplots(figsize=(11, 3.6))
    for name, series in data.items():
        dd = (series / series.cummax() - 1) * 100
        ax.plot(dd.index, dd, label=f"{name}（最深 {dd.min():.1f}%）",
                color=color_of(name), linewidth=1.2)
    ax.set_title("回撤对比（%）")
    ax.set_ylabel("回撤 (%)")
    ax.legend(loc="lower left", fontsize=9)
    ax.grid(True, alpha=0.35)
    return fig_to_base64(fig)


def plot_yearly(yearly_df):
    """逐年收益分组柱状图"""
    fig, ax = plt.subplots(figsize=(11, 4.2))
    x = np.arange(len(yearly_df))
    width = 0.8 / len(yearly_df.columns)
    for i, name in enumerate(yearly_df.columns):
        ax.bar(x - 0.4 + width * (i + 0.5), yearly_df[name] * 100, width,
               label=name, color=color_of(name))
    ax.set_xticks(x)
    ax.set_xticklabels([str(int(y)) for y in yearly_df.index],
                       rotation=90 if len(yearly_df) > 20 else 0, fontsize=9)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_title("逐年收益对比（%）")
    ax.set_ylabel("年度收益 (%)")
    ax.legend(fontsize=9)
    ax.grid(True, axis="y", alpha=0.35)
    return fig_to_base64(fig)


def plot_rolling_1y(data):
    """滚动 1 年收益率曲线"""
    fig, ax = plt.subplots(figsize=(11, 3.8))
    for name, series in data.items():
        roll = (series.pct_change(TRADING_DAYS) * 100).dropna()
        ax.plot(roll.index, roll, label=name, color=color_of(name), linewidth=1.2)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_title("滚动 1 年收益率（%）")
    ax.set_ylabel("滚动 1 年收益 (%)")
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.35)
    return fig_to_base64(fig)


# ---------------------------------------------------------------------------
# HTML 片段
# ---------------------------------------------------------------------------
def pct_text(value, digits=2):
    """带颜色的百分比文本"""
    color = "#c0392b" if value < 0 else "#1e8449"
    return f'<span style="color:{color};font-weight:600">{value * 100:+.{digits}f}%</span>'


def pct_cell(value, digits=2):
    return f"<td>{pct_text(value, digits)}</td>"


def build_metrics_table(stats):
    """核心指标对比表（行=指标，列=标的）"""
    names = list(stats.keys())
    rows = [
        ("区间", lambda s: f"{s['start'].date()} ~ {s['end'].date()}"),
        ("期初价", lambda s: f"{s['start_price']:.2f}"),
        ("期末价", lambda s: f"{s['end_price']:.2f}"),
        (f"{INITIAL_INVESTMENT:,.0f} 美元变为", lambda s: f"<b>{s['final_value']:,.0f}</b>"),
        ("累计总收益", lambda s: pct_text(s["total_return"])),
        ("年化收益 CAGR", lambda s: pct_text(s["cagr"])),
        ("年化波动率", lambda s: f"{s['annual_vol'] * 100:.2f}%"),
        ("Sharpe (rf=0)", lambda s: f"{s['sharpe']:.2f}"),
        ("Sortino (rf=0)", lambda s: f"{s['sortino']:.2f}"),
        ("最大回撤", lambda s: pct_text(s["max_drawdown"])),
        ("最大回撤区间", lambda s: f"{s['dd_peak'].date()} → {s['dd_trough'].date()}"),
        ("最长水下交易日", lambda s: f"{s['underwater_days']} 天"),
        ("最好年份", lambda s: f"{s['best_year_label']} 年 {pct_text(s['best_year'])}"),
        ("最差年份", lambda s: f"{s['worst_year_label']} 年 {pct_text(s['worst_year'])}"),
        ("上涨年份占比", lambda s: f"{s['up_year_ratio'] * 100:.0f}%"),
    ]
    head = "<tr><th style='text-align:left'>指标</th>" + \
           "".join(f"<th>{n}</th>" for n in names) + "</tr>"
    body = ""
    for label, fn in rows:
        body += f"<tr><td style='text-align:left'>{label}</td>" + \
                "".join(f"<td>{fn(stats[n])}</td>" for n in names) + "</tr>"
    return f"<table><thead>{head}</thead><tbody>{body}</tbody></table>"


def build_yearly_table(yearly_df):
    """逐年收益表（行=年份）"""
    head = "<tr><th>年份</th>" + "".join(f"<th>{c}</th>" for c in yearly_df.columns) + "</tr>"
    body = ""
    for year, row in yearly_df.iterrows():
        body += f"<tr><td><b>{int(year)}</b></td>" + \
                "".join(pct_cell(row[c]) for c in yearly_df.columns) + "</tr>"
    return f"<table><thead>{head}</thead><tbody>{body}</tbody></table>"


def build_corr_table(data, label):
    """相关系数矩阵（日收益）"""
    rets = pd.DataFrame({k: v.pct_change() for k, v in data.items()}).dropna()
    corr = rets.corr()
    head = "<tr><th>" + label + "</th>" + "".join(f"<th>{c}</th>" for c in corr.columns) + "</tr>"
    body = ""
    for idx, row in corr.iterrows():
        body += f"<tr><td><b>{idx}</b></td>" + \
                "".join(f"<td>{row[c]:.3f}</td>" for c in corr.columns) + "</tr>"
    return f"<table><thead>{head}</thead><tbody>{body}</tbody></table>"


def segment_cagr(series, block_years=5):
    """把区间切成若干 block_years 段，返回每段 CAGR"""
    start, end = series.index[0], series.index[-1]
    result, cur = {}, start
    while cur < end:
        nxt = min(cur + pd.DateOffset(years=block_years), end)
        seg = series.loc[cur:nxt]
        if len(seg) > 20:
            years = (seg.index[-1] - seg.index[0]).days / 365.25
            result[f"{cur.year}–{nxt.year}"] = (seg.iloc[-1] / seg.iloc[0]) ** (1 / years) - 1
        cur = nxt
    return pd.Series(result)


def build_segment_table(data, block_years=5):
    """分段（默认每 5 年）年化收益对比表"""
    seg = pd.DataFrame({name: segment_cagr(s, block_years) for name, s in data.items()})
    head = "<tr><th>区间</th>" + "".join(f"<th>{c}</th>" for c in seg.columns) + "</tr>"
    body = ""
    for label, row in seg.iterrows():
        body += f"<tr><td><b>{label}</b></td>" + \
                "".join(pct_cell(row[c]) for c in seg.columns) + "</tr>"
    return f"<table><thead>{head}</thead><tbody>{body}</tbody></table>"


def build_key_findings(stats):
    """自动生成"核心结论"文字"""
    ranked = sorted(stats.items(), key=lambda kv: kv[1]["cagr"], reverse=True)
    best_name, best = ranked[0]
    worst_name, worst = ranked[-1]
    calmest = min(stats.items(), key=lambda kv: kv[1]["annual_vol"])
    deepest = min(stats.items(), key=lambda kv: kv[1]["max_drawdown"])
    lines = [
        f"<b>谁涨得最多</b>：{best_name} 年化 {best['cagr'] * 100:+.2f}%，"
        f"累计 {best['total_return'] * 100:+.1f}%（1 万美元 → {best['final_value']:,.0f}）；"
        f"{worst_name} 年化 {worst['cagr'] * 100:+.2f}%，两者年化相差 "
        f"{(best['cagr'] - worst['cagr']) * 100:.2f} 个百分点。",
        f"<b>谁最稳</b>：{calmest[0]} 年化波动 {calmest[1]['annual_vol'] * 100:.1f}%，"
        f"最大回撤最深的是 {deepest[0]}（{deepest[1]['max_drawdown'] * 100:.1f}%，"
        f"{deepest[1]['dd_peak'].date()} → {deepest[1]['dd_trough'].date()}）。",
        f"<b>风险调整后</b>：Sharpe 最高的是 "
        f"{max(stats.items(), key=lambda kv: kv[1]['sharpe'])[0]}"
        f"（{max(s['sharpe'] for s in stats.values()):.2f}）。",
        "<b>最差年份</b>：" + "；".join(
            f"{name} {s['worst_year_label']} 年 {s['worst_year'] * 100:+.1f}%"
            for name, s in stats.items()) + "。",
    ]
    return "<br>".join(lines)


def build_html(end_date, sections, generated_at):
    """组装完整 HTML 报告"""
    cards = ""
    for sec in sections:
        table_rows_note = f'<p class="legend">{sec["note"]}</p>'
        cards += f"""
  <div class="card">
    <h1>📈 {sec['label']}（{sec['start']} ~ {sec['end']}）</h1>
    {table_rows_note}
    <h2>核心结论</h2>
    <p class="note">{sec['findings']}</p>
  </div>

  <div class="card">
    <h2>① 核心指标对比</h2>
    {sec['metrics_table']}
    <p class="legend">Adj Close 复权价计算；Sharpe/Sortino 采用 rf=0、日收益年化；最大回撤为区间内最深一次。</p>
  </div>

  <div class="card">
    <h2>② 累计净值曲线</h2>
    <img src="data:image/png;base64,{sec['nav_img']}" alt="净值曲线">
  </div>

  <div class="card">
    <h2>③ 回撤对比</h2>
    <img src="data:image/png;base64,{sec['dd_img']}" alt="回撤">
  </div>

  <div class="card">
    <h2>④ 逐年收益</h2>
    {sec['yearly_table']}
    <img src="data:image/png;base64,{sec['yearly_img']}" alt="逐年收益">
    <p class="legend">首年（{sec['start'].year}）为 {sec['start']} 起的部分年度，末年（{end_date.year}）为年初至 {end_date} 的部分年度。</p>
  </div>

  <div class="card">
    <h2>⑤ 每 5 年年化收益（分段考察）</h2>
    {sec['segment_table']}
  </div>

  <div class="card">
    <h2>⑥ 日收益相关系数</h2>
    {sec['corr_table']}
  </div>

  <div class="card">
    <h2>⑦ 滚动 1 年收益率（择时难度参考）</h2>
    <img src="data:image/png;base64,{sec['rolling_img']}" alt="滚动1年收益">
  </div>
"""

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>QQQ / SPY / BRK-B 长期表现报告 - {end_date}</title>
<style>
  body {{ font-family: "Microsoft YaHei","PingFang SC","Segoe UI",sans-serif;
        background:#f4f6f8; margin:0; color:#2c3e50; }}
  .wrap {{ max-width:1120px; margin:0 auto; padding:24px; }}
  h1 {{ color:#1a1a2e; border-bottom:3px solid #3498db; padding-bottom:10px; font-size:26px; }}
  h2 {{ color:#34495e; margin-top:8px; font-size:19px; }}
  .card {{ background:#fff; border-radius:10px; padding:20px 24px;
          box-shadow:0 2px 8px rgba(0,0,0,.08); margin:18px 0; }}
  .asof {{ color:#7f8c8d; font-size:14px; margin-top:-6px; }}
  table {{ border-collapse:collapse; width:100%; background:#fff;
          border-radius:8px; overflow:hidden; margin:6px 0 10px; }}
  th,td {{ border:1px solid #ecf0f1; padding:8px 10px; text-align:center; font-size:13.5px; }}
  th {{ background:#3498db; color:#fff; font-weight:600; }}
  tr:nth-child(even) {{ background:#f8fafb; }}
  .note {{ line-height:2.0; color:#34495e; }}
  .lead {{ font-size:15px; color:#1a1a2e; background:#eef6fd; border-left:4px solid #3498db;
          padding:10px 14px; border-radius:6px; margin:14px 0 6px; }}
  .legend {{ color:#7f8c8d; font-size:13px; }}
  img {{ max-width:100%; border-radius:8px; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>📊 QQQ / SPY / BRK-B · 过去 30 年 &amp; 20 年表现报告</h1>
  <p class="asof">数据截至 <b>{end_date}</b> ｜ 收益率口径：Adj Close（复权价，含分红再投资）｜
     生成时间 {generated_at} ｜ 数据来源：yfinance / 东方财富 / Sina（见文末说明）</p>
  <p class="lead">{end_date.year} 年巴菲特去世，特此对伯克希尔·哈撒韦（BRK-B）与两大指数（QQQ、SPY）的长期回报做一次客观对比。</p>
{cards}
  <div class="card">
    <h2>数据说明与局限</h2>
    <p class="note">
      1. <b>标的</b>：QQQ（纳斯达克100 ETF）、SPY（标普500 ETF）、BRK-B（伯克希尔·哈撒韦 B 类股）。<br>
      2. <b>口径</b>：全部使用复权收盘价（Adj Close），即含分红再投资的「总回报」；BRK-B 不分红，
         其价格走势本身就等于总回报。<br>
      3. <b>30 年窗口的 QQQ</b>：QQQ 于 1999-03-10 才上市，不存在 30 年历史，故用 ^NDX
         纳斯达克100 价格指数代理。指数不含分红，因此这部分的 QQQ 收益被<b>低估约 0.4~0.5 个百分点/年</b>，
         真实 QQQ 表现应略好于表中数字。<br>
      4. <b>数据拼接</b>：更早的历史来自 Yahoo Finance，最近几个月来自东方财富（Yahoo 对本机 IP 限流），
         接缝处已按价格比例对齐，日收益已做异常检查。<br>
      5. <b>历史不代表未来</b>：本报告仅做历史统计，不构成投资建议。
    </p>
  </div>
</div>
</body>
</html>"""
    return html


def main():
    apply_font()
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 1. 加载全部序列
    series_map = {}
    for ticker in TICKERS:
        series_map[ticker] = load_price_series(ticker)
        print(f"{ticker:>6}: {series_map[ticker].index.min().date()} ~ "
              f"{series_map[ticker].index.max().date()}  n={len(series_map[ticker])}")

    # 统一截止日：三个主标的都有数据的最后一个交易日
    end_date = min(series_map[t].index.max() for t in ["QQQ", "SPY", "BRK-B"])
    print(f"\n报告截止日: {end_date.date()}\n")

    sections = []
    for window in WINDOWS:
        data = {}
        for display, key in window["mapping"].items():
            label = display if key == display else f"{display}（{key} 代理）"
            data[label] = slice_window(series_map[key], end_date, window["years"])

        start_date = min(s.index.min() for s in data.values())
        stats = {name: compute_metrics(s) for name, s in data.items()}
        yearly_df = pd.DataFrame({name: s["yearly"] for name, s in stats.items()})

        print(f"=== {window['label']}（{start_date.date()} ~ {end_date.date()}）===")
        for name, s in stats.items():
            print(f"  {name:<20} 累计 {s['total_return']*100:8.2f}%  年化 {s['cagr']*100:6.2f}%  "
                  f"波动 {s['annual_vol']*100:5.2f}%  Sharpe {s['sharpe']:5.2f}  "
                  f"最大回撤 {s['max_drawdown']*100:7.2f}%")
        print()

        sections.append({
            "label": window["label"],
            "start": start_date.date(),
            "end": end_date.date(),
            "note": window["note"],
            "findings": build_key_findings(stats),
            "metrics_table": build_metrics_table(stats),
            "nav_img": plot_nav(data),
            "dd_img": plot_drawdown(data),
            "yearly_table": build_yearly_table(yearly_df),
            "yearly_img": plot_yearly(yearly_df),
            "segment_table": build_segment_table(data),
            "corr_table": build_corr_table(data, "日收益相关"),
            "rolling_img": plot_rolling_1y(data),
        })

    html = build_html(end_date.date(), sections, generated_at)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = os.path.join(OUTPUT_DIR, "report.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print("报告已生成:", path)


if __name__ == "__main__":
    main()




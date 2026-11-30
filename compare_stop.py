"""
손절 규칙 비교 — 나머지는 현재 설정(D안) 그대로
  python3 compare_stop.py
결과: out/compare_stop.csv
"""
import argparse
import os
import pandas as pd

from strategy import StrategyConfig
from universe import nasdaq_top, apply_exclude
from data import download
from backtest import run_backtest, ticker_report

VARIANTS = [
    ("① 손절 없음", dict(stop_loss_pct=None)),
    ("② -10%", dict(stop_loss_pct=0.10)),
    ("③ -15%", dict(stop_loss_pct=0.15)),
    ("④ -20%", dict(stop_loss_pct=0.20)),
    ("⑤ -25% ★현재", dict(stop_loss_pct=0.25)),
    ("⑥ -15%, 2단계까지만", dict(stop_loss_pct=0.15, stop_loss_max_stage=2)),
    ("⑦ -20%, 2단계까지만", dict(stop_loss_pct=0.20, stop_loss_max_stage=2)),
]


def one(data, cfg, start, end):
    tr, eq, st, lc = run_backtest(data, cfg, 1_000_000, start=start, end=end)
    f = tr[tr.qty > 0]
    sells = f[f.side == "SELL"]
    g = lambda k: sells[sells.stage == k]
    _, pnl = ticker_report(tr, st, lc, eq)
    peak = eq["market_value"].max()
    net = eq["equity"].iloc[-1] - eq["equity"].iloc[0]
    unreal = pnl.sum() - sells.pnl.sum()
    held = sum(1 for s in st.values() if s.shares)
    dd = (eq["equity"] - eq["equity"].cummax()).min()          # 최대 평가손실 구간(달러)
    return {
        "손절 회수/손익": f"{len(g('STOP'))} / {g('STOP').pnl.sum():,.0f}",
        "BRK 회수/손익": f"{len(g('BRK'))} / {g('BRK').pnl.sum():,.0f}",
        "실현손익": round(sells.pnl.sum()),
        "미실현(기간말)": round(unreal),
        "기간말 보유": held,
        "순수익": round(net),
        "투입대비": f"{net / peak:.1%}" if peak else "-",
        "최대낙폭($)": round(dd),
        "최대손실 종목": f"{pnl.idxmin()} {pnl.min():,.0f}" if len(pnl) else "-",
        "최대투입": round(peak),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--full-start", default="2021-01-01")
    a = ap.parse_args()

    tickers = apply_exclude(nasdaq_top(30))
    data = download(tickers, start="2020-06-01")
    periods = [(f"{y}년", f"{y}-01-01", f"{y}-12-31") for y in a.years]
    periods.append((f"{a.full_start[:4]}~현재 전체", a.full_start, None))

    rows = []
    for vname, kw in VARIANTS:
        cfg = StrategyConfig(**kw)
        for pname, s, e in periods:
            rows.append({"손절 규칙": vname, "기간": pname, **one(data, cfg, s, e)})
        print(f"  {vname} 완료")

    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_stop.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 240)
    for pname, gdf in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(gdf.drop(columns="기간").set_index("손절 규칙").to_string())


if __name__ == "__main__":
    main()

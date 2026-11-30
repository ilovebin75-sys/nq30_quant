"""
매도 규칙 조합 비교 — 매도3(S3) 기준 x 이탈 전량매도(BRK) 기준
  python3 compare_exit.py
결과: out/compare_exit.csv
"""
import argparse
import os
import pandas as pd

from strategy import StrategyConfig
from universe import nasdaq_top, apply_exclude
from data import download
from backtest import run_backtest, ticker_report

VARIANTS = [
    ("0 이전 (S3 구름하단 / BRK 구름하단)", dict(s3_line="cloud_bot", brk_line="cloud_bot")),
    ("A S3 전환선 / BRK 구름하단", dict(s3_line="tenkan", brk_line="cloud_bot")),
    ("B S3 전환선 / BRK 구름상단(반등후)", dict(s3_line="tenkan", brk_line="cloud_top")),
    ("C S3 전환선 / BRK 기준선(반등후)", dict(s3_line="tenkan", brk_line="kijun")),
    ("D S3 전환선 / BRK 전환선(반등후) ★현재", dict(s3_line="tenkan", brk_line="tenkan")),
]


def one(data, cfg, start, end):
    tr, eq, st, lc = run_backtest(data, cfg, 1_000_000, start=start, end=end)
    f = tr[tr.qty > 0]
    sells = f[f.side == "SELL"]
    g = lambda k: sells[sells.stage == k]
    _, pnl = ticker_report(tr, st, lc, eq)
    peak = eq["market_value"].max()
    net = eq["equity"].iloc[-1] - eq["equity"].iloc[0]
    w = pnl[pnl > 0]
    return {
        "S3 회수/손익": f"{len(g('S3'))} / {g('S3').pnl.sum():,.0f}",
        "BRK 회수/손익": f"{len(g('BRK'))} / {g('BRK').pnl.sum():,.0f}",
        "손절 회수/손익": f"{len(g('STOP'))} / {g('STOP').pnl.sum():,.0f}",
        "실현손익": round(sells.pnl.sum()),
        "총수익(실현+미실현)": round(pnl.sum()),
        "순수익": round(net),
        "투입대비": f"{net / peak:.1%}" if peak else "-",
        "수익/손실 종목": f"{len(w)}/{(pnl < 0).sum()}",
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
            rows.append({"조합": vname, "기간": pname, **one(data, cfg, s, e)})
        print(f"  {vname} 완료")

    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_exit.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 240)
    for pname, gdf in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(gdf.drop(columns="기간").set_index("조합").to_string())


if __name__ == "__main__":
    main()

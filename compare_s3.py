"""
매도3(S3) 기준 비교 백테스트 — 나머지 규칙은 현재 설정 그대로
  python3 compare_s3.py                       # 2025, 2026 + 2021~현재 전체
  python3 compare_s3.py --years 2024 2025 2026
결과: out/compare_s3.csv
"""
import argparse
import os
import pandas as pd

from strategy import StrategyConfig
from universe import nasdaq_top, apply_exclude
from data import download
from backtest import run_backtest, ticker_report

VARIANTS = [
    ("① 전환선 이탈 ★현재", dict(s3_line="tenkan")),
    ("② 기준선 이탈", dict(s3_line="kijun")),
    ("③ 구름 상단 이탈", dict(s3_line="cloud_top")),
    ("④ 구름 하단 이탈", dict(s3_line="cloud_bot")),
    ("⑤ S2 후 고점 -8%", dict(s3_trail_pct=0.08)),
]


def one(data, cfg, start, end):
    tr, eq, st, lc = run_backtest(data, cfg, 1_000_000, start=start, end=end)
    f = tr[tr.qty > 0]
    s3 = f[f.stage == "S3"]
    _, pnl = ticker_report(tr, st, lc, eq)
    peak = eq["market_value"].max()
    net = eq["equity"].iloc[-1] - eq["equity"].iloc[0]
    sells = f[f.side == "SELL"]
    return {
        "S3 회수": len(s3),
        "S3 손익": round(s3.pnl.sum()),
        "S3 건당": round(s3.pnl.mean()) if len(s3) else 0,
        "실현손익": round(sells.pnl.sum()),
        "총수익(실현+미실현)": round(pnl.sum()),
        "순수익": round(net),
        "투입대비": f"{net / peak:.1%}" if peak else "-",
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
            rows.append({"S3 기준": vname, "기간": pname, **one(data, cfg, s, e)})
        print(f"  {vname} 완료")

    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_s3.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 220)
    for pname, g in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(g.drop(columns="기간").set_index("S3 기준").to_string())


if __name__ == "__main__":
    main()

"""
체결 타이밍 비교 — 신호 다음날 시가(현재) vs 신호 당일 종가(장 마감 직전 주문)
  python3 compare_timing.py
결과: out/compare_timing.csv
나머지 규칙은 현재 설정 그대로 (상위 30, 5/10/30주, D안 매도, 손절 -25%)
※ '당일 종가'는 종가를 미리 안다고 가정 → 실제(15:45 가격으로 판단)보다 약간 낙관적
"""
import argparse
import os
import pandas as pd

from strategy import StrategyConfig
from universe import nasdaq_top, apply_exclude
from data import download
from backtest import run_backtest, ticker_report

VARIANTS = [
    ("A 다음날 시가 (현재)", dict(fill="next_open", slippage=0.0005)),
    ("B 당일 종가", dict(fill="same_close", slippage=0.0005)),
    ("C 당일 종가 + 슬리피지 0.3%", dict(fill="same_close", slippage=0.003)),
]
STAGES = ["B1", "B2", "B3", "S1", "S2", "S3", "STOP", "BRK"]


def one(data, cfg, start, end, kw):
    tr, eq, st, lc = run_backtest(data, cfg, 1_000_000, start=start, end=end, **kw)
    f = tr[tr.qty > 0]
    sells = f[f.side == "SELL"]
    _, pnl = ticker_report(tr, st, lc, eq)
    peak = eq["market_value"].max()
    net = eq["equity"].iloc[-1] - eq["equity"].iloc[0]
    row = {
        "매수 회수": int((f.side == "BUY").sum()),
        "매도 회수": len(sells),
        "실현손익": round(sells.pnl.sum()),
        "총수익(실현+미실현)": round(pnl.sum()),
        "순수익": round(net),
        "최대투입": round(peak),
        "투입대비": f"{net / peak:.1%}" if peak else "-",
        "매도 승률": f"{(sells.pnl > 0).mean():.0%}" if len(sells) else "-",
        "최대낙폭($)": round((eq["equity"] - eq["equity"].cummax()).min()),
    }
    for k in ("STOP", "BRK"):
        g = sells[sells.stage == k]
        row[f"{k} 손익"] = round(g.pnl.sum())
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--full-start", default="2021-01-01")
    a = ap.parse_args()

    cfg = StrategyConfig()
    tickers = apply_exclude(nasdaq_top(30))
    data = download(tickers, start="2020-06-01")
    periods = [(f"{y}년", f"{y}-01-01", f"{y}-12-31") for y in a.years]
    periods.append((f"{a.full_start[:4]}~현재 전체", a.full_start, None))

    rows = []
    for vname, kw in VARIANTS:
        for pname, s, e in periods:
            rows.append({"체결 방식": vname, "기간": pname, **one(data, cfg, s, e, kw)})
        print(f"  {vname} 완료")

    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_timing.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 240)
    for pname, g in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(g.drop(columns="기간").set_index("체결 방식").to_string())


if __name__ == "__main__":
    main()

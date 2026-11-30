"""
NQ30 매수 수량 비교 (2026-11-28) — 상위 30, 지금 실매매 규칙(손절 -25%, BRK 는 B3 부터)
  python3 compare_qty_nq30.py            (맥 터미널, 인터넷 필요 / 1~2분)
결과: out/compare_qty_nq30.csv
  A 현재 1/2/6주 · D 1/4/6주 · E 1/4/10주 (B1/B2/B3). 매도 수량은 그대로 S1 1주, S2 2주, S3 잔량
단계당 $3,000 상한은 그대로 → 주가 $300 넘는 종목은 B3 10주를 다 못 삼
당일 종가 체결, 수수료 0.25%. 지금 순위로 고정(생존 편향), 하루 신규 B1 2종목 제한 미반영
"""
import argparse
import os
from dataclasses import replace

import pandas as pd

from strategy import StrategyConfig
from data import download
from backtest_nq60 import band, row
from compare_b25 import stage_n

VARIANTS = [("A 현재 1/2/6", (1, 2, 6)), ("D 1/4/6", (1, 4, 6)), ("E 1/4/10", (1, 4, 10))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    a = ap.parse_args()
    g = band(1, 30)
    data = download(g, start="2020-06-01")
    rows = []
    for vname, q in VARIANTS:
        cfg = replace(StrategyConfig(), buy_qty=q)
        for y in a.years:
            s, e = f"{y}-01-01", f"{y}-12-31"
            rows.append({"수량": vname, "연도": y, **row(data, cfg, s, e), **stage_n(data, cfg, s, e)})
        print(f"  {vname} 완료")
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_qty_nq30.csv", index=False, encoding="utf-8-sig")
    cols = ["수량", "B1", "B2", "B3", "매도 회수", "최대투입", "실현손익", "순수익", "투입대비", "매도 승률", "최대낙폭($)"]
    pd.set_option("display.width", 220)
    for y, gg in df.groupby("연도", sort=False):
        print(f"\n── {y}년 ──")
        print(gg[cols].set_index("수량").to_string())


if __name__ == "__main__":
    main()

"""
B1 RSI 조건 비교 (2026-11-27) — NQ60(31~60위) 중심, NQ30(1~30위) 참고
  python3 compare_b1_rsi.py            (맥 터미널, 인터넷 필요 / 1~3분)
결과: out/compare_b1_rsi.csv
  A 기존   : 종가 < 구름 하단 + RSI 31 초과 → 30 이하로 하락
  B 반등형 : 종가 < 구름 하단 + RSI 전일 30 이하 → 당일 30 초과 (b1_rsi_mode="cross_up")
나머지는 현재 설정 그대로 (1/2/6주, 단계당 $3,000, B1 $1,000 초과 제외, D안 매도, 손절 -25%, 당일 종가 체결)
한계: 지금 순위로 고정(생존 편향), 하루 신규 B1 2종목 제한·전략 간 종목 제외 미반영
"""
import argparse
import os
from dataclasses import replace

import pandas as pd

from strategy import StrategyConfig
from data import download
from backtest_nq60 import band, row

VARIANTS = [("A 기존(30 이하로 하락)", {}), ("B 반등형(30 위로 회복)", dict(b1_rsi_mode="cross_up"))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--full-start", default="2021-01-01")
    a = ap.parse_args()
    groups = [("NQ60", band(31, 60)), ("NQ30", band(1, 30))]
    data = download(sorted({t for _, g in groups for t in g}), start="2020-06-01")
    periods = [(f"{y}년", f"{y}-01-01", f"{y}-12-31") for y in a.years]
    periods.append((f"{a.full_start[:4]}~현재 전체", a.full_start, None))
    rows = []
    for gname, g in groups:
        d = {t: data[t] for t in g if t in data}
        for vname, kw in VARIANTS:
            cfg = replace(StrategyConfig(), **kw)
            for pname, s, e in periods:
                rows.append({"전략": gname, "B1 조건": vname, "기간": pname, **row(d, cfg, s, e)})
            print(f"  {gname} {vname} 완료")
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_b1_rsi.csv", index=False, encoding="utf-8-sig")
    cols = ["전략", "B1 조건", "매수 회수", "매도 회수", "총매수금액", "최대투입", "순수익", "투입대비",
            "매도 승률", "최대낙폭($)", "STOP 손익"]
    pd.set_option("display.width", 240)
    for pname, g in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(g[cols].set_index(["전략", "B1 조건"]).to_string())


if __name__ == "__main__":
    main()

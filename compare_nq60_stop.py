"""
NQ60 손절 규칙 비교 (2026-11-27) — 나스닥100 31~60위
  python3 compare_nq60_stop.py            (맥 터미널, 인터넷 필요 / 1~3분)
결과: out/compare_nq60_stop.csv
  A 기존   : 단계 무관 평단 -25% 손절만
  B 새 규칙: + B1 보유 중 평단 -10% 손절, B2 보유 중 B1 신호봉 저가 이하 손절 (nq60.py 에 적용된 규칙)
나머지는 현재 설정 그대로 (1/2/6주, 단계당 $3,000, B1 $1,000 초과 제외, D안 매도, 당일 종가 체결)
한계: 지금 순위로 고정(생존 편향), 하루 신규 B1 2종목 제한·전략 간 종목 제외 미반영
"""
import argparse
import os
from dataclasses import replace

import pandas as pd

from strategy import StrategyConfig
from data import download
from backtest_nq60 import band, row

VARIANTS = [("A 기존(-25%만)", {}), ("B 새 규칙(B1 -10%, B2 B1저가)", dict(stop_b1_pct=0.10, stop_b2_b1_low=True))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--full-start", default="2021-01-01")
    a = ap.parse_args()
    g = band(31, 60)
    data = download(g, start="2020-06-01")
    periods = [(f"{y}년", f"{y}-01-01", f"{y}-12-31") for y in a.years]
    periods.append((f"{a.full_start[:4]}~현재 전체", a.full_start, None))
    rows = []
    for vname, kw in VARIANTS:
        cfg = replace(StrategyConfig(), **kw)
        for pname, s, e in periods:
            rows.append({"손절": vname, "기간": pname, **row(data, cfg, s, e)})
        print(f"  {vname} 완료")
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_nq60_stop.csv", index=False, encoding="utf-8-sig")
    cols = ["손절", "매수 회수", "매도 회수", "총매수금액", "최대투입", "순수익", "투입대비", "매도 승률",
            "최대낙폭($)", "STOP 손익", "BRK 손익"]
    pd.set_option("display.width", 240)
    for pname, gg in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(gg[cols].set_index("손절").to_string())


if __name__ == "__main__":
    main()

"""
단계별 손절 비교 (2026-11-27) — NQ30(1~30위)·NQ60(31~60위)
  python3 compare_stop2.py            (맥 터미널, 인터넷 필요 / 1~3분)
결과: out/compare_stop2.csv
  A 기존   : 단계 무관 평단 -25% 손절만
  B 새 규칙: + B1 보유 중 평단 -10%, B2 보유 중 B1 신호봉 저가 이하 → 전량 손절 (지금 실매매에 적용된 규칙)
나머지는 현재 설정 그대로 (1/2/6주, 단계당 $3,000, B1 $1,000 초과 제외, D안 매도, 당일 종가 체결, 수수료 0.25%)
한계: 지금 순위로 고정(생존 편향), 하루 신규 B1 2종목 제한·전략 간 종목 제외 미반영
"""
import argparse
import os
from dataclasses import replace

import pandas as pd

from strategy import StrategyConfig
from data import download
from backtest_nq60 import band, row

VARIANTS = [("A 기존(-25%만)", {}), ("B 새 손절", dict(stop_b1_pct=0.10, stop_b2_b1_low=True))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--full-start", default="2021-01-01")
    a = ap.parse_args()
    groups = [("NQ30", band(1, 30)), ("NQ60", band(31, 60))]
    data = download(sorted({t for _, g in groups for t in g}), start="2020-06-01")
    periods = [(f"{y}년", f"{y}-01-01", f"{y}-12-31") for y in a.years]
    periods.append((f"{a.full_start[:4]}~현재 전체", a.full_start, None))
    rows = []
    for gname, g in groups:
        d = {t: data[t] for t in g if t in data}
        for vname, kw in VARIANTS:
            cfg = replace(StrategyConfig(), **kw)
            for pname, s, e in periods:
                rows.append({"전략": gname, "손절": vname, "기간": pname, **row(d, cfg, s, e)})
            print(f"  {gname} {vname} 완료")
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_stop2.csv", index=False, encoding="utf-8-sig")
    cols = ["전략", "손절", "매수 회수", "매도 회수", "최대투입", "실현손익", "순수익", "투입대비", "매도 승률",
            "최대낙폭($)", "STOP 손익"]
    pd.set_option("display.width", 240)
    for pname, g in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(g[cols].set_index(["전략", "손절"]).to_string())


if __name__ == "__main__":
    main()

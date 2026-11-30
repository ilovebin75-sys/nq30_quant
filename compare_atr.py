"""
ATR(N) 손절 + EMA10 청산 시나리오 (2026-11-30) — NQ30(1~30위)·NQ60(31~60위)
  python3 compare_atr.py            (맥 터미널, 인터넷 필요 / 1~3분)
결과: out/compare_atr.csv
매수: NQ30 현재 버전 그대로 (B1 1주 → B2 4주 → B3 6주, 단계당 $3,000, B1 $1,000 초과 제외)
  현재   : NQ30 = 매도 S1~S3, 손절 -25%, BRK / NQ60 = NQ60 현재 규칙(1/2/6주, B1 -10%, B2 B1저가 손절)
  시나리오1: B1·B2·B3 매수할 때마다 손절가 = 그 매수가 - 2N (보유 전체), 종가 < EMA10 이면 전량 청산
  시나리오2: 시나리오1에서 -2N 대신 -3N
  (2026-11-30 추가) 각 시나리오의 청산선을 EMA10 대신 EMA20 으로 한 경우도 함께
  N = ATR(20), Wilder 평균. EMA10 청산은 매수 후 종가가 EMA10 위로 한 번 올라간 뒤부터 적용
  (B1 은 RSI 30 이하에서 사므로 그날 종가는 거의 항상 EMA10 아래 → 바로 적용하면 다음날 바로 팔림)
당일 종가 체결, 수수료 0.25%. 지금 순위로 고정(생존 편향), 하루 신규 B1 2종목 제한·전략 간 종목 제외 미반영
"""
import argparse
import os
from dataclasses import replace

import pandas as pd

from strategy import StrategyConfig
from data import download
from backtest_nq60 import band, row
from compare_b25 import stage_n

BUY = dict(buy_qty=(1, 4, 6))
SC1 = dict(BUY, exit_mode="atr_ema", atr_mult=2.0)
SC2 = dict(BUY, exit_mode="atr_ema", atr_mult=3.0)
SC1_20 = dict(SC1, ema_exit=20)
SC2_20 = dict(SC2, ema_exit=20)
GROUPS = [
    ("NQ30", (1, 30), [("현재 NQ30", BUY), ("시나리오1 (-2N, EMA10)", SC1), ("시나리오2 (-3N, EMA10)", SC2),
                       ("시나리오1 (-2N, EMA20)", SC1_20), ("시나리오2 (-3N, EMA20)", SC2_20)]),
    ("NQ60", (31, 60), [("현재 NQ60", dict(stop_b1_pct=0.10, stop_b2_b1_low=True)),
                        ("시나리오1 (-2N, EMA10)", SC1), ("시나리오2 (-3N, EMA10)", SC2),
                        ("시나리오1 (-2N, EMA20)", SC1_20), ("시나리오2 (-3N, EMA20)", SC2_20)]),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    a = ap.parse_args()
    tick = sorted({t for _, r, _ in GROUPS for t in band(*r)})
    data = download(tick, start="2020-06-01")
    rows = []
    for gname, r, vs in GROUPS:
        d = {t: data[t] for t in band(*r) if t in data}
        for vname, kw in vs:
            cfg = replace(StrategyConfig(), **kw)
            for y in a.years:
                s, e = f"{y}-01-01", f"{y}-12-31"
                sn = stage_n(d, cfg, s, e)
                rows.append({"전략": gname, "규칙": vname, "연도": y, **row(d, cfg, s, e),
                             "B1": sn["B1"], "B2": sn["B2"], "B3": sn["B3"], "손절": sn["STOP"]})
            print(f"  {gname} {vname} 완료")
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_atr.csv", index=False, encoding="utf-8-sig")
    cols = ["전략", "규칙", "B1", "B2", "B3", "매도 회수", "최대투입", "실현손익", "순수익", "투입대비",
            "매도 승률", "최대낙폭($)", "손절"]
    pd.set_option("display.width", 240)
    for y, g in df.groupby("연도", sort=False):
        print(f"\n── {y}년 ──")
        print(g[cols].set_index(["전략", "규칙"]).to_string())


if __name__ == "__main__":
    main()

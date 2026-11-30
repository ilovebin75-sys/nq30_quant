"""
B2.5 + BRK 적용 시점 비교 (2026-11-28) — NQ30(1~30위), 참고로 NQ60(31~60위)
  python3 compare_b25_brk.py            (맥 터미널, 인터넷 필요 / 1~3분)
결과: out/compare_b25_brk.csv
  A 현재 : B1(1주) → B2(2주) → B3(6주)
  B B2.5 : B2 이후 종가가 구름 상단을 처음 돌파한 날 3주 추가 (BRK 는 B3 부터)
  C B2.5 + BRK : B 에 더해 BRK(전환선 반등 후 이탈·구름 하단 이탈 전량매도)를 B2.5 매수 후부터 적용
조건: NQ30 = 지금 실매매 규칙(손절 -25%), NQ60 = NQ60 규칙(B1 -10%, B2 B1저가 손절). 당일 종가 체결, 수수료 0.25%
한계: 지금 순위로 고정(생존 편향), 하루 신규 B1 2종목 제한·전략 간 종목 제외 미반영
"""
import argparse
import os
from dataclasses import replace

import pandas as pd

from strategy import StrategyConfig
from data import download
from backtest import run_backtest
from backtest_nq60 import band, row

VARIANTS = [("A 현재", {}), ("B B2.5 추가", dict(b25_qty=3)),
            ("C B2.5 + BRK B2.5부터", dict(b25_qty=3, brk_from_b25=True))]


def stage_n(data, cfg, s, e):
    tr, *_ = run_backtest(data, cfg, 1_000_000, start=s, end=e, fill="same_close", slippage=0.0005)
    f = tr[tr.qty > 0]
    return {k: int((f.stage == k).sum()) for k in ("B1", "B2", "B2.5", "B3", "BRK", "STOP")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--full-start", default="2021-01-01")
    a = ap.parse_args()
    groups = [("NQ30", band(1, 30), {}), ("NQ60", band(31, 60), dict(stop_b1_pct=0.10, stop_b2_b1_low=True))]
    data = download(sorted({t for _, g, _ in groups for t in g}), start="2020-06-01")
    periods = [(f"{y}년", f"{y}-01-01", f"{y}-12-31") for y in a.years]
    periods.append((f"{a.full_start[:4]}~현재 전체", a.full_start, None))
    rows = []
    for gname, g, base in groups:
        d = {t: data[t] for t in g if t in data}
        for vname, kw in VARIANTS:
            cfg = replace(StrategyConfig(), **base, **kw)
            for pname, s, e in periods:
                rows.append({"전략": gname, "규칙": vname, "기간": pname, **row(d, cfg, s, e), **stage_n(d, cfg, s, e)})
            print(f"  {gname} {vname} 완료")
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_b25_brk.csv", index=False, encoding="utf-8-sig")
    cols = ["전략", "규칙", "B1", "B2", "B2.5", "B3", "매도 회수", "최대투입", "실현손익", "순수익", "투입대비",
            "매도 승률", "최대낙폭($)", "BRK", "STOP"]
    pd.set_option("display.width", 260)
    for pname, g in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(g[cols].set_index(["전략", "규칙"]).to_string())


if __name__ == "__main__":
    main()

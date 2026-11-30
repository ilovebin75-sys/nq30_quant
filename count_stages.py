"""
단계별 매수·매도 건수 (2026-11-28) — 지금 실매매 조건 그대로
  python3 count_stages.py              (맥 터미널, 인터넷 필요 / 1~2분)
  python3 count_stages.py --nq60       (NQ60 조건·31~60위도 같이)
결과: out/count_stages.csv
NQ30 = 상위 30, live.py 의 LIVE_CFG (지금은 기존 규칙: 1/2/6주, 단계당 $3,000, B1 $1,000 초과 제외, 손절 -25%)
NQ60 = 31~60위, nq60.py 의 NQ60_CFG (B1 -10%, B2 B1저가 손절)
당일 종가 체결, 수수료 0.25%. 지금 순위로 고정, 하루 신규 B1 2종목 제한 미반영
"""
import argparse
import os
from dataclasses import replace

import pandas as pd

from strategy import StrategyConfig
from data import download
from backtest import run_backtest
from backtest_nq60 import band

STAGES = ["B1", "B2", "B3", "S1", "S2", "S3", "STOP", "BRK"]


def counts(name, data, cfg, years):
    tr, *_ = run_backtest(data, cfg, 1_000_000, start=f"{min(years)}-01-01", fill="same_close", slippage=0.0005)
    tr["연도"] = pd.to_datetime(tr["date"]).dt.year
    rows = []
    for y in years:
        t = tr[tr["연도"] == y]
        f = t[t.qty > 0]
        r = {"전략": name, "연도": y}
        for s in STAGES:
            r[s] = int((f.stage == s).sum())
        skip = t[(t.qty == 0) & (t.side == "BUY")]
        r["현금부족 미체결"] = len(skip)
        r["B1 종목수"] = int(f[f.stage == "B1"].ticker.nunique())
        rows.append(r)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--nq60", action="store_true")
    a = ap.parse_args()
    import live
    groups = [("NQ30", band(1, 30), replace(StrategyConfig(), **live.LIVE_CFG))]
    if a.nq60:
        groups.append(("NQ60", band(31, 60), replace(StrategyConfig(), stop_b1_pct=0.10, stop_b2_b1_low=True)))
    data = download(sorted({t for _, g, _ in groups for t in g}), start="2020-06-01")
    rows = []
    for name, g, cfg in groups:
        rows += counts(name, {t: data[t] for t in g if t in data}, cfg, a.years)
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/count_stages.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 200)
    print("\n단계별 체결 건수 (매수 B1~B3 / 매도 S1~S3·STOP·BRK)")
    print(df.set_index(["전략", "연도"]).to_string())


if __name__ == "__main__":
    main()

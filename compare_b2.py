"""
B1 이후 B2(구름 아래 골든크로스)를 못 거친 종목 처리 비교 — 2026-11-24
  python3 compare_b2.py            (맥 터미널, 인터넷 필요 / 1~3분)
결과: out/compare_b2.csv
  A 현재 규칙           : B1 → (구름 아래 골든크로스) B2 → B3. B2 없으면 B3 못 감
  B B2 구름 조건 해제    : B2 를 구름 위·안에서 난 골든크로스로도 매수 (buy2_require_below=False)
  C B2 건너뛰기 허용     : B1 상태에서 구름 돌파 후 눌림이면 바로 B3 (b3_from_b1=True)
  D B + C              : 둘 다
나머지는 현재 설정 그대로 (상위 30, 1/2/6주, 단계당 $3,000, B1 $1,000 초과 제외, D안 매도, 손절 -25%, 당일 종가 체결)
※ 하루 신규 B1 2종목 제한은 live.py 에만 있어 백테스트에는 반영 안 됨
"""
import argparse
import os
from dataclasses import replace

import pandas as pd

from strategy import StrategyConfig
from universe import nasdaq_top, apply_exclude
from data import download
from compare_timing import one

VARIANTS = [
    ("A 현재 규칙", {}),
    ("B B2 구름 조건 해제", dict(buy2_require_below=False)),
    ("C B2 건너뛰기 허용", dict(b3_from_b1=True)),
    ("D B+C", dict(buy2_require_below=False, b3_from_b1=True)),
]


def stage_counts(data, cfg, s, e):
    from backtest import run_backtest
    tr, *_ = run_backtest(data, cfg, 1_000_000, start=s, end=e, fill="same_close", slippage=0.0005)
    f = tr[tr.qty > 0]
    c = f.groupby("stage").size()
    skip = int(f.get("reason", pd.Series(dtype=str)).astype(str).str.contains("B2 건너뜀").sum())
    return {f"{k} 회수": int(c.get(k, 0)) for k in ("B1", "B2", "B3")} | {"B3(건너뜀)": skip}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2022, 2023, 2024, 2025, 2026])
    ap.add_argument("--full-start", default="2021-01-01")
    a = ap.parse_args()
    base = StrategyConfig()
    tickers = apply_exclude(nasdaq_top(30))
    data = download(tickers, start="2020-06-01")
    periods = [(f"{y}년", f"{y}-01-01", f"{y}-12-31") for y in a.years]
    periods.append((f"{a.full_start[:4]}~현재 전체", a.full_start, None))
    rows = []
    for vname, kw in VARIANTS:
        cfg = replace(base, **kw)
        for pname, s, e in periods:
            r = one(data, cfg, s, e, dict(fill="same_close", slippage=0.0005))
            if pname.endswith("전체"):
                r |= stage_counts(data, cfg, s, e)
            rows.append({"규칙": vname, "기간": pname, **r})
        print(f"  {vname} 완료")
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_b2.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 260)
    for pname, g in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(g.drop(columns="기간").set_index("규칙").dropna(axis=1, how="all").to_string())


if __name__ == "__main__":
    main()

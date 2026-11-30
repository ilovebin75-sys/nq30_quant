"""
NQ60 백테스트 — 나스닥100 시가총액 31~60위, NQ30 과 같은 규칙 (2026-11-27)
  python3 backtest_nq60.py                 (맥 터미널, 인터넷 필요 / 1~3분)
  python3 backtest_nq60.py --years 2024 2025 2026
결과: out/backtest_nq60.csv  (연도별 + 2021~현재 전체, 비교용으로 NQ30 상위 30 도 같이)
규칙: strategy.py 현재 설정 그대로 (1/2/6주, 단계당 $3,000, B1 $1,000 초과 제외, D안 매도, 손절 -25%), 당일 종가 체결,
      수수료 0.25%, 슬리피지 0.05%
한계: ① 대상 = 지금(2026-11) 내장 순위 31~60위 고정 (과거 날짜별 순위 데이터 없음 → 생존 편향)
      ② 하루 신규 B1 2종목 제한, NQ30 진행 종목 제외는 live.py 에만 있어 반영 안 됨
"""
import argparse
import os

import pandas as pd

from strategy import StrategyConfig
from universe import CURRENT_BY_CAP, EXCLUDE
from data import download
from backtest import run_backtest
from compare_timing import one


def band(lo, hi):
    base = [t for t in CURRENT_BY_CAP if t.upper() not in EXCLUDE and t != "GOOG"]
    return base[lo - 1:hi]


def row(data, cfg, s, e):
    r = one(data, cfg, s, e, dict(fill="same_close", slippage=0.0005))
    tr, *_ = run_backtest(data, cfg, 1_000_000, start=s, end=e, fill="same_close", slippage=0.0005)
    f = tr[tr.qty > 0]
    buys = f[f.side == "BUY"]
    r["총매수금액"] = round((buys.qty * buys.price).sum())
    r["매수 종목수"] = int(buys.ticker.nunique())
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--full-start", default="2021-01-01")
    a = ap.parse_args()
    cfg = StrategyConfig()
    groups = [("NQ60 (31~60위)", band(31, 60)), ("NQ30 (1~30위, 비교)", band(1, 30))]
    tickers = sorted({t for _, g in groups for t in g})
    print(f"NQ60 대상 {len(groups[0][1])}종목: {', '.join(groups[0][1])}")
    data = download(tickers, start="2020-06-01")
    periods = [(f"{y}년", f"{y}-01-01", f"{y}-12-31") for y in a.years]
    periods.append((f"{a.full_start[:4]}~현재 전체", a.full_start, None))
    rows = []
    for gname, g in groups:
        d = {t: data[t] for t in g if t in data}
        for pname, s, e in periods:
            rows.append({"전략": gname, "기간": pname, **row(d, cfg, s, e)})
        print(f"  {gname} 완료 ({len(d)}종목 데이터)")
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/backtest_nq60.csv", index=False, encoding="utf-8-sig")
    cols = ["전략", "매수 회수", "매도 회수", "매수 종목수", "총매수금액", "최대투입", "순수익", "투입대비",
            "실현손익", "매도 승률", "최대낙폭($)"]
    pd.set_option("display.width", 240)
    for pname, g in df.groupby("기간", sort=False):
        print(f"\n── {pname} ──")
        print(g[cols].set_index("전략").to_string())


if __name__ == "__main__":
    main()

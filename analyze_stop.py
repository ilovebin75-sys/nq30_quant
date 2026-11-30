"""
손절(STOP) 원인 분석 (2026-11-27) — NQ60(31~60위) vs NQ30(1~30위)
  python3 analyze_stop.py            (맥 터미널, 인터넷 필요 / 1~3분)
결과: out/stop_trades.csv (손절 건별), 화면에 요약
각 손절 건: 종목, 손절일, 그 사이클에서 몇 단계까지 샀는지, 첫 매수~손절 기간, 매수 후 구름 위로 올라간 적 있는지, 손실
현재 설정 그대로, 2021~현재, 당일 종가 체결 (생존 편향·하루 2종목 제한 미반영은 다른 백테스트와 같음)
"""
import os

import pandas as pd

from strategy import StrategyConfig
from indicators import add_indicators
from data import download
from backtest import run_backtest
from backtest_nq60 import band


def stop_rows(name, data, cfg, start="2021-01-01"):
    tr, *_ = run_backtest(data, cfg, 1_000_000, start=start, fill="same_close", slippage=0.0005)
    tr = tr[tr.qty > 0].sort_values("date")
    ind = {t: add_indicators(df, cfg) for t, df in data.items()}
    out, cyc = [], {}
    for _, r in tr.iterrows():
        c = cyc.setdefault(r.ticker, {"first": None, "stages": [], "cost": 0.0})
        if r.side == "BUY":
            c["first"] = c["first"] or r.date
            c["stages"].append(r.stage)
            c["cost"] += r.qty * r.price
        elif r.pos_after == 0:
            if r.stage == "STOP":
                df = ind[r.ticker].loc[c["first"]:r.date]
                out.append(dict(전략=name, 종목=r.ticker, 첫매수=c["first"].date(), 손절일=r.date.date(),
                                보유일수=(r.date - c["first"]).days, 최고단계=max(c["stages"]),
                                매수단계=" ".join(c["stages"]), 투입=round(c["cost"]), 손실=round(r.pnl),
                                구름위_간적=bool((df["Close"] > df["cloud_top"]).any())))
            cyc.pop(r.ticker, None)
    return out


def main():
    cfg = StrategyConfig()
    groups = [("NQ60", band(31, 60)), ("NQ30", band(1, 30))]
    data = download(sorted({t for _, g in groups for t in g}), start="2020-06-01")
    rows = []
    for name, g in groups:
        rows += stop_rows(name, {t: data[t] for t in g if t in data}, cfg)
    df = pd.DataFrame(rows)
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/stop_trades.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 240)
    for name, g in df.groupby("전략", sort=False):
        print(f"\n══ {name}: 손절 {len(g)}건, 손실 합계 ${g['손실'].sum():,} ══")
        print("[최고 매수단계별]")
        print(g.groupby("최고단계").agg(건수=("손실", "size"), 손실합계=("손실", "sum"), 평균보유일=("보유일수", "mean")).round(0).to_string())
        print("[매수 후 구름 위로 올라간 적]")
        print(g.groupby("구름위_간적").agg(건수=("손실", "size"), 손실합계=("손실", "sum")).to_string())
        print("[연도별]")
        print(g.groupby(pd.to_datetime(g["손절일"]).dt.year).agg(건수=("손실", "size"), 손실합계=("손실", "sum")).to_string())
        print("[손실 큰 종목 상위 8]")
        print(g.groupby("종목").agg(건수=("손실", "size"), 손실합계=("손실", "sum")).sort_values("손실합계").head(8).to_string())


if __name__ == "__main__":
    main()

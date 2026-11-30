"""
단계별 매수금액 상한($3,000) 효과 비교 — 2026-11-21
  python3 compare_cap.py
조건: 현재 설정 그대로 (상위 30, 1/2/6주, D안 매도, 손절 -25%, 당일 종가 체결)
"""
from dataclasses import replace
from strategy import StrategyConfig
from universe import nasdaq_top, apply_exclude
from data import download
from backtest import run_backtest

tk = apply_exclude(nasdaq_top(30))
data = download(tk, start="2020-06-01")
for name, cap in [("상한 없음", None), ("$3,000 상한", 3000.0)]:
    cfg = replace(StrategyConfig(), max_buy_usd=cap)
    for y0, y1 in [("2025-01-01", "2025-12-31"), ("2026-01-01", "2026-12-31"), ("2021-01-01", "2026-12-31")]:
        tr, eq, st, lc = run_backtest(data, cfg, 1_000_000, start=y0, end=y1)
        b = tr[(tr.side == "BUY") & (tr.qty > 0)]
        s = tr[(tr.side == "SELL") & (tr.qty > 0)]
        print(f"{name:10} {y0[:4]}~{y1[:4]}  매수 {len(b):4}건 ${(b.qty * b.price).sum():>10,.0f}  "
              f"실현손익 ${s.pnl.sum():>9,.0f}  순수익(평가포함) ${eq['equity'].iloc[-1] - eq['equity'].iloc[0]:>9,.0f}  "
              f"최대투입 ${eq['market_value'].max():>9,.0f}")

"""
시가총액 상위 N개 종목별 성과 비교 (기본: 20, 30, 40, 50, 100)
  python3 compare_topn.py --start 2021-01-01
  python3 compare_topn.py --start 2021-01-01 --sizes 10 20 50
결과: out/compare_topn.csv
※ 순위는 '현재' 시가총액 기준 → 과거에 큰 종목을 미리 아는 셈이라 결과가 다소 낙관적일 수 있음
"""
import argparse
import os
import pandas as pd

from strategy import StrategyConfig
from universe import nasdaq100, apply_exclude
from data import download
from backtest import run_backtest, ticker_report


def market_caps(tickers):
    import yfinance as yf
    caps = {}
    for t in tickers:
        try:
            caps[t] = yf.Ticker(t).fast_info["market_cap"] or 0
        except Exception:
            caps[t] = 0
    return pd.Series(caps).sort_values(ascending=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--capital", type=float, default=1_000_000)
    ap.add_argument("--sizes", nargs="*", type=int, default=[20, 30, 40, 50, 100])
    ap.add_argument("--stop-loss", type=float, default=0.25)
    ap.add_argument("--no-breakdown-all", action="store_true")
    a = ap.parse_args()

    cfg = StrategyConfig(stop_loss_pct=a.stop_loss or None, breakdown_sells_all=not a.no_breakdown_all)
    tickers = apply_exclude(nasdaq100())
    warm = (pd.Timestamp(a.start) - pd.Timedelta(days=200)).strftime("%Y-%m-%d")
    data = download(tickers, start=warm)
    print("시가총액 조회 중...")
    caps = market_caps(list(data))
    ranked = [t for t in caps.index if t in data]
    # GOOG/GOOGL 같은 회사 중복은 하나로 (GOOGL 우선)
    if "GOOG" in ranked and "GOOGL" in ranked:
        ranked.remove("GOOG")
    print("시총 상위 10:", ", ".join(ranked[:10]))

    rows = []
    for n in a.sizes:
        sub = {t: data[t] for t in ranked[:n]}
        tr, eq, st, lc = run_backtest(sub, cfg, a.capital, start=a.start)
        rep, pnl = ticker_report(tr, st, lc, eq)
        win, lose = pnl[pnl > 0], pnl[pnl < 0]
        net = eq["equity"].iloc[-1] - eq["equity"].iloc[0]
        peak = eq["market_value"].max()
        rows.append({
            "구분": f"상위 {len(sub)}",
            "총 투입금액(최대동시)": round(peak),
            "총 수익금액(실현+미실현)": round(pnl.sum()),
            "수수료차감 순수익": round(net),
            "투입대비 수익률": f"{net / peak:.1%}" if peak else "-",
            "투자종목수": len(pnl),
            "수익종목수": len(win), "수익금액": round(win.sum()),
            "손실종목수": len(lose), "손실금액": round(lose.sum()),
            "최대수익": f"{pnl.idxmax()} {pnl.max():,.0f}" if len(pnl) else "-",
            "최대손실": f"{pnl.idxmin()} {pnl.min():,.0f}" if len(pnl) else "-",
        })
        print(f"  상위 {n} 완료")

    df = pd.DataFrame(rows).set_index("구분")
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/compare_topn.csv", encoding="utf-8-sig")
    pd.set_option("display.width", 200)
    print("\n" + df.T.to_string())


if __name__ == "__main__":
    main()

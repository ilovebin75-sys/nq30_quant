"""
포트폴리오 백테스트
  python backtest.py --start 2021-01-01 --capital 1000000
  python backtest.py --stop-loss 0.10                  # 손절 10%
  python backtest.py --stop-loss 0 --no-breakdown-all # 안전장치 없이(원래 문구만)
결과: out/trades.csv, out/equity.csv, out/by_ticker.csv
"""
import argparse
import os
import numpy as np
import pandas as pd

from indicators import add_indicators
from strategy import StrategyConfig, TickerState, evaluate_bar, apply_fill

COLS = ["Open", "High", "Low", "Close", "rsi", "macd", "macd_sig", "cloud_top", "cloud_bot", "tenkan", "kijun", "atr", "ema_exit"]


def run_backtest(data: dict[str, pd.DataFrame], cfg: StrategyConfig, capital=1_000_000.0,
                 commission=0.0025, slippage=0.0005, start=None, end=None, fill="same_close"):
    """fill: "same_close" = 신호 당일 종가 체결 (현재 실매매: 장 마감 직전 판단·종가 LOC, 2026-11-20~)
             "next_open"  = 신호 다음 거래일 시가 체결 (2026-11-19까지 실매매 방식)"""
    ind = {t: add_indicators(df, cfg) for t, df in data.items()}
    dates = sorted(set().union(*[d.index for d in ind.values()]))
    if start:
        dates = [d for d in dates if d >= pd.Timestamp(start)]
    if end:
        dates = [d for d in dates if d <= pd.Timestamp(end)]

    cash = capital
    states = {t: TickerState() for t in ind}
    pending: dict[str, list] = {t: [] for t in ind}
    last_close = {t: np.nan for t in ind}
    prev_row = {t: None for t in ind}
    rows = {t: d[COLS].to_dict("index") for t, d in ind.items()}
    trades, equity = [], []

    for dt in dates:
        for t in ind:
            bar = rows[t].get(dt)
            if bar is None:
                continue
            st = states[t]
            def execute(orders, base):
                nonlocal cash
                for o in orders:
                    if o.side == "BUY":
                        px = base * (1 + slippage)
                        qty = min(o.qty, int(cash // (px * (1 + commission))))
                        if qty <= 0:
                            trades.append(dict(date=dt, ticker=t, side="BUY", stage=o.stage, qty=0,
                                               price=px, note="현금부족 미체결"))
                            continue
                        cash -= qty * px * (1 + commission)
                    else:
                        px = base * (1 - slippage)
                        qty = min(o.qty, st.shares)
                        cash += qty * px * (1 - commission)
                    cost_before = st.avg_cost
                    apply_fill(st, o.side, qty, px)
                    pnl = (px - cost_before) * qty - qty * px * commission if o.side == "SELL" else None
                    trades.append(dict(date=dt, ticker=t, side=o.side, stage=o.stage, qty=qty,
                                       price=round(px, 4), pnl=pnl, reason=o.reason,
                                       pos_after=st.shares))

            # 1) 전일 신호 → 오늘 시가 체결
            execute(pending[t], bar["Open"])
            pending[t] = []
            # 2) 오늘 종가로 신호 판정
            if prev_row[t] is not None:
                orders = evaluate_bar(st, bar, prev_row[t], cfg)
                if fill == "same_close":
                    execute(orders, bar["Close"])      # 당일 종가 체결
                else:
                    pending[t] = orders
            prev_row[t] = bar
            last_close[t] = bar["Close"]
        mv = sum(states[t].shares * last_close[t] for t in ind if states[t].shares)
        equity.append(dict(date=dt, cash=cash, market_value=mv, equity=cash + mv))

    tr = pd.DataFrame(trades)
    eq = pd.DataFrame(equity).set_index("date")
    return tr, eq, states, last_close


def summarize(tr, eq, states, last_close, capital, bench=None):
    e = eq["equity"]
    years = max((e.index[-1] - e.index[0]).days / 365.25, 1e-9)
    mdd = (e / e.cummax() - 1).min()
    s = {
        "기간": f"{e.index[0].date()} ~ {e.index[-1].date()}",
        "최종자산": round(e.iloc[-1], 0),
        "총수익률": f"{e.iloc[-1] / capital - 1:.2%}",
        "CAGR": f"{(e.iloc[-1] / capital) ** (1 / years) - 1:.2%}",
        "MDD": f"{mdd:.2%}",
        "체결건수": int((tr["qty"] > 0).sum()) if len(tr) else 0,
    }
    mv = eq["market_value"]
    peak_used = mv.max()
    profit = e.iloc[-1] - capital
    s["평균 투자비중"] = f"{(mv / e).mean():.1%}"
    s["최대 투입금액"] = round(peak_used, 0)
    if peak_used > 0:
        s["최대투입 대비 수익률"] = f"{profit / peak_used:.2%}"
    if bench is not None and len(bench):
        b = bench.loc[e.index[0]:e.index[-1]]
        s["QQQ 보유 수익률(비교)"] = f"{b.iloc[-1] / b.iloc[0] - 1:.2%}"
    by = pd.DataFrame()
    if len(tr):
        sells = tr[(tr.side == "SELL") & (tr.qty > 0)]
        by = sells.groupby("ticker")["pnl"].agg(실현손익="sum", 매도횟수="count")
        open_pos = {t: dict(보유=st.shares, 평단=round(st.avg_cost, 2), 매수단계=st.buy_stage,
                            매도단계=st.sell_stage,
                            평가손익=round((last_close[t] - st.avg_cost) * st.shares, 2))
                    for t, st in states.items() if st.shares}
        by = by.join(pd.DataFrame(open_pos).T, how="outer").sort_values("실현손익", ascending=False)
        s["실현손익합"] = round(sells["pnl"].sum(), 0)
        s["승률(매도건)"] = f"{(sells['pnl'] > 0).mean():.1%}" if len(sells) else "-"
    return s, by


def ticker_report(tr, states, last_close, eq):
    """종목 단위 손익 요약 (실현 + 미실현)"""
    t = tr[tr.qty > 0]
    buys, sells = t[t.side == "BUY"], t[t.side == "SELL"]
    realized = sells.groupby("ticker")["pnl"].sum()
    unreal = pd.Series({k: (last_close[k] - st.avg_cost) * st.shares
                        for k, st in states.items() if st.shares}, dtype=float)
    pnl = realized.add(unreal, fill_value=0).reindex(buys.ticker.unique(), fill_value=0)
    win, lose = pnl[pnl > 0], pnl[pnl < 0]
    r = {
        "누적 매수금액": round((buys.qty * buys.price).sum(), 0),
        "최대 동시 투입금액": round(eq["market_value"].max(), 0),
        "총 수익금액(실현+미실현)": round(pnl.sum(), 0),
        "  └ 실현 / 미실현": f"{realized.sum():,.0f} / {unreal.sum():,.0f}",
        "수수료 차감 후 순수익": round(eq["equity"].iloc[-1] - eq["equity"].iloc[0], 0),
        "투자 종목수": len(pnl),
        "수익 종목수 / 수익금액": f"{len(win)}개 / {win.sum():,.0f}",
        "손실 종목수 / 손실금액": f"{len(lose)}개 / {lose.sum():,.0f}",
        "최대 수익 종목": f"{pnl.idxmax()} {pnl.max():,.0f}",
        "최대 손실 종목": f"{pnl.idxmin()} {pnl.min():,.0f}",
    }
    return r, pnl.sort_values(ascending=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--capital", type=float, default=1_000_000)
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--stop-loss", type=float, default=0.25, help="손절 비율(0이면 끔)")
    ap.add_argument("--no-breakdown-all", action="store_true", help="구름 하단 이탈 전량매도 끄기")
    ap.add_argument("--pullback", default="into_cloud", choices=["into_cloud", "down_day"])
    ap.add_argument("--top", type=int, default=30, help="시총 상위 N종목 (기본 30, 100이면 전체)")
    ap.add_argument("--refresh-top", action="store_true", help="야후 시가총액으로 순위 다시 계산")
    ap.add_argument("--exclude", nargs="*", default=[], help="추가로 제외할 종목")
    ap.add_argument("--rsi-sell-mode", default="cross", choices=["cross", "level"])
    a = ap.parse_args()

    from universe import nasdaq100, nasdaq_top, apply_exclude
    from data import download
    cfg = StrategyConfig(stop_loss_pct=a.stop_loss or None, breakdown_sells_all=not a.no_breakdown_all,
                         pullback_mode=a.pullback, rsi_sell_mode=a.rsi_sell_mode)
    tickers = apply_exclude(a.tickers or nasdaq_top(a.top, a.refresh_top), a.exclude)
    warm = (pd.Timestamp(a.start) - pd.Timedelta(days=200)).strftime("%Y-%m-%d")  # 지표 워밍업
    data = download(tickers, start=warm)
    tr, eq, states, lc = run_backtest(data, cfg, a.capital, start=a.start)
    try:
        bench = download(["QQQ"], start=warm)["QQQ"]["Close"]
    except Exception:
        bench = None
    s, by = summarize(tr, eq, states, lc, a.capital, bench)
    os.makedirs("out", exist_ok=True)
    tr.to_csv("out/trades.csv", index=False, encoding="utf-8-sig")
    eq.to_csv("out/equity.csv", encoding="utf-8-sig")
    by.to_csv("out/by_ticker.csv", encoding="utf-8-sig")
    for k, v in s.items():
        print(f"{k:>14}: {v}")
    rep, pnl = ticker_report(tr, states, lc, eq)
    pnl.rename("손익").to_csv("out/pnl_by_ticker.csv", encoding="utf-8-sig")
    print("\n── 종목 단위 요약 ──")
    for k, v in rep.items():
        print(f"{k:>20}: {v}")
    print("  (종목별 손익에는 매수 수수료가 빠져 있어 순수익보다 조금 큼)")
    print("\n수익 상위 5:", ", ".join(f"{k} {v:,.0f}" for k, v in pnl.head(5).items()))
    print("손실 상위 5:", ", ".join(f"{k} {v:,.0f}" for k, v in pnl.tail(5)[::-1].items()))
    print("\n상위 종목\n", by.head(15).to_string())


if __name__ == "__main__":
    main()

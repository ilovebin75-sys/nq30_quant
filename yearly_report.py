"""
연도별 백테스트 (해마다 1월 1일에 빈 계좌로 새로 시작)
  python3 yearly_report.py                    # 2025, 2026
  python3 yearly_report.py --years 2023 2024 2025 2026
조건: 현재 설정 그대로 (시총 상위 30, 제외 종목 반영, D안 매도, 손절 -25%)
결과: out/yearly_report.csv
※ 연말에 아직 보유 중인 종목은 그해 마지막 종가로 평가(미실현)
"""
import argparse
import os
import pandas as pd

from strategy import StrategyConfig
from universe import nasdaq_top, apply_exclude
from data import download
from backtest import run_backtest, ticker_report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=[2025, 2026])
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--capital", type=float, default=1_000_000)
    a = ap.parse_args()

    cfg = StrategyConfig()
    tickers = apply_exclude(nasdaq_top(a.top))
    warm = f"{min(a.years) - 1}-06-01"            # 지표 워밍업용 이전 데이터
    data = download(tickers, start=warm)

    rows, stage_tables = [], {}
    order = ["B1", "B2", "B3", "S1", "S2", "S3", "STOP", "BRK"]
    bq, sq = cfg.buy_qty, cfg.sell_qty
    names = {"B1": f"매수1 (RSI 30↓, {bq[0]}주)", "B2": f"매수2 (골든크로스, {bq[1]}주)", "B3": f"매수3 (구름돌파 후 눌림, {bq[2]}주)",
             "S1": f"매도1 (데드크로스, {sq[0]}주)", "S2": f"매도2 (RSI 55↓, {sq[1]}주)", "S3": "매도3 (전환선 이탈, 잔량)",
             "STOP": "손절 (-25%, 전량)", "BRK": "이탈 전량매도 (B3 보유분, 전환선)"}
    for y in a.years:
        tr, eq, st, lc = run_backtest(data, cfg, a.capital, start=f"{y}-01-01", end=f"{y}-12-31")
        if eq.empty:
            continue
        name = f"{y}년 ({eq.index[0]:%m/%d}~{eq.index[-1]:%m/%d})"
        if tr.empty or (tr.qty > 0).sum() == 0:
            rows.append({"구분": name, "투자종목수": 0})
            continue
        rep, pnl = ticker_report(tr, st, lc, eq)
        f = tr[tr.qty > 0].copy()
        os.makedirs("out", exist_ok=True)
        f.to_csv(f"out/trades_{y}.csv", index=False, encoding="utf-8-sig")
        f["금액"] = f.qty * f.price
        f["이익"] = f.pnl.where(f.pnl > 0, 0)
        f["손실"] = f.pnl.where(f.pnl < 0, 0)
        g = f.groupby("stage").agg(회수=("qty", "size"), 주식수=("qty", "sum"), 금액=("금액", "sum"),
                                   이익=("이익", "sum"), 손실=("손실", "sum"), 손익=("pnl", "sum"))
        g = g.reindex([k for k in order if k in g.index])
        g.loc[[k for k in g.index if k in ("B1", "B2", "B3")], ["이익", "손실", "손익"]] = float("nan")   # 매수는 손익 없음
        g.index = [names[k] for k in g.index]
        b, sl = f[f.side == "BUY"], f[f.side == "SELL"]
        g.loc["매수 합계"] = [len(b), b.qty.sum(), b["금액"].sum(), float("nan"), float("nan"), float("nan")]
        g.loc["매도 합계"] = [len(sl), sl.qty.sum(), sl["금액"].sum(), sl["이익"].sum(), sl["손실"].sum(), sl.pnl.sum()]
        stage_tables[y] = g
        win, lose = pnl[pnl > 0], pnl[pnl < 0]
        peak = eq["market_value"].max()
        net = eq["equity"].iloc[-1] - eq["equity"].iloc[0]
        real = tr[(tr.side == "SELL") & (tr.qty > 0)].pnl.sum()
        rows.append({
            "구분": name,
            "총 투입금액(최대 동시)": f"${peak:,.0f}",
            "총 수익금액(실현+미실현)": f"${pnl.sum():,.0f}",
            "  └ 실현 / 미실현": f"${real:,.0f} / ${pnl.sum() - real:,.0f}",
            "수수료 차감 순수익": f"${net:,.0f}",
            "투입 대비 수익률": f"{net / peak:.1%}" if peak else "-",
            "투자종목수": len(pnl),
            "수익종목수 / 수익금액": f"{len(win)}개 / ${win.sum():,.0f}",
            "손실종목수 / 손실금액": f"{len(lose)}개 / ${lose.sum():,.0f}",
            "최대 수익 종목": f"{pnl.idxmax()} ${pnl.max():,.0f}",
            "최대 손실 종목": f"{pnl.idxmin()} ${pnl.min():,.0f}",
            "연말 보유 종목수": sum(1 for s in st.values() if s.shares),
        })

    df = pd.DataFrame(rows).set_index("구분").T
    os.makedirs("out", exist_ok=True)
    df.to_csv("out/yearly_report.csv", encoding="utf-8-sig")
    pd.set_option("display.width", 200)
    print("\n" + df.to_string())
    for y, g in stage_tables.items():
        out = g.copy()
        out["회수"] = out["회수"].astype(int)
        out["주식수"] = out["주식수"].astype(int)
        out["금액"] = out["금액"].map(lambda v: f"${v:,.0f}")
        for col in ("이익", "손실", "손익"):
            out[col] = out[col].map(lambda v: "" if pd.isna(v) else f"${v:,.0f}")
        out.rename(columns={"이익": "총수익", "손실": "총손실", "손익": "순손익"}, inplace=True)
        print(f"\n── {y}년 단계별 매수·매도 ──")
        print(out.to_string())
        g.to_csv(f"out/stages_{y}.csv", encoding="utf-8-sig")


if __name__ == "__main__":
    main()

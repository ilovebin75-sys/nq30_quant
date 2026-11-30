"""
특정 날짜 '최종 종가' 기준 매수1(B1) 신호 확인 — 조회 전용(주문·장부 변경 없음)
  python3 check_signal.py ASML GOOGL MU NFLX PLTR            # 가장 최근 확정 종가
  python3 check_signal.py ASML GOOGL --date 2026-11-20
B1 조건: 종가 < 구름 하단 + RSI(14)가 31 초과였던 적이 있은 뒤 처음 30 이하
"""
import argparse
import pandas as pd

from strategy import StrategyConfig
from indicators import add_indicators
from data import download


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (기본: 가장 최근 봉)")
    a = ap.parse_args()
    cfg = StrategyConfig()
    data = download([t.upper() for t in a.tickers], period="1y")
    rows = []
    for t, raw in data.items():
        df = add_indicators(raw, cfg)
        if a.date:
            df = df[df.index <= pd.Timestamp(a.date)]
        if len(df) < 3:
            continue
        cur = df.iloc[-1]
        # 직전 봉까지 RSI 무장 상태 (31 초과 → 무장, 30 이하 → 해제)
        armed = False
        for v in df["rsi"].iloc[:-1].dropna():
            if v > cfg.rsi_arm:
                armed = True
            elif v <= cfg.rsi_buy:
                armed = False
        below = cur["Close"] < cur["cloud_bot"]
        rsi_ok = armed and cur["rsi"] <= cfg.rsi_buy
        rows.append({
            "종목": t, "날짜": str(df.index[-1].date()), "종가": round(cur["Close"], 2),
            "전일 RSI": round(df["rsi"].iloc[-2], 1), "RSI": round(cur["rsi"], 1),
            "구름 하단": round(cur["cloud_bot"], 2), "구름 아래": "O" if below else "X",
            "RSI 30 하향": "O" if rsi_ok else ("이미 30 이하였음" if not armed else "X"),
            "B1 신호(종가 기준)": "★ 예" if (below and rsi_ok) else "아니오",
        })
    pd.set_option("display.width", 200)
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()

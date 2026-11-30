"""합성 데이터로 단계 순서·수량 규칙 검증:  python test_strategy.py"""
import numpy as np
import pandas as pd
from strategy import StrategyConfig
from backtest import run_backtest, summarize


def synth(seed, n=1500):
    rng = np.random.default_rng(seed)
    drift = np.repeat(rng.choice([-0.004, -0.001, 0.002, 0.004], size=n // 60 + 1), 60)[:n]
    ret = drift + rng.normal(0, 0.018, n)
    close = 100 * np.exp(np.cumsum(ret))
    op = close * np.exp(rng.normal(0, 0.005, n))
    hi = np.maximum(op, close) * (1 + abs(rng.normal(0, 0.008, n)))
    lo = np.minimum(op, close) * (1 - abs(rng.normal(0, 0.008, n)))
    idx = pd.bdate_range("2019-01-01", periods=n)
    return pd.DataFrame(dict(Open=op, High=hi, Low=lo, Close=close, Volume=1e6), index=idx)


def check(tr):
    for t, g in tr[tr.qty > 0].groupby("ticker"):
        pos, bstage, sstage, selling = 0, 0, 0, False
        for _, r in g.iterrows():
            if r.side == "BUY":
                assert not selling, f"{t}: 매도 사이클 중 매수"
                exp = {"B1": 1, "B2": 2, "B3": 3}[r.stage]
                assert exp == bstage + 1, f"{t}: 매수 단계 순서 위반 {r.stage} after B{bstage}"
                bstage = exp
                pos += r.qty
            else:
                if r.stage in ("S1", "S2", "S3"):
                    exp = int(r.stage[1])
                    assert exp == sstage + 1, f"{t}: 매도 단계 순서 위반 {r.stage}"
                    sstage = exp
                selling = True
                pos -= r.qty
                assert pos >= 0
                if pos == 0:
                    bstage, sstage, selling = 0, 0, False
            assert pos == r.pos_after, f"{t}: 수량 불일치"


if __name__ == "__main__":
    data = {f"T{i:02d}": synth(i) for i in range(40)}
    for name, cfg in [("기본(손절15%+이탈전량)", StrategyConfig()),
                      ("down_day+level", StrategyConfig(pullback_mode="down_day", rsi_sell_mode="level")),
                      ("안전장치 끔", StrategyConfig(stop_loss_pct=None, breakdown_sells_all=False))]:
        tr, eq, st, lc = run_backtest(data, cfg, capital=10_000_000)
        check(tr)
        s, by = summarize(tr, eq, st, lc, 10_000_000)
        stages = tr[tr.qty > 0].stage.value_counts().to_dict()
        print(f"[{name}] OK  단계별 체결: {stages}")
    print("모든 검증 통과")


def test_entry_gate():
    """allow_entry=False면 B1은 막히고, 이미 진행 중인 종목의 B2·매도는 그대로 진행"""
    from strategy import TickerState, evaluate_bar
    cfg = StrategyConfig()
    base = dict(Close=90, cloud_top=110, cloud_bot=100, macd=-1, macd_sig=0)
    # B1 조건 성립 상황
    st = TickerState(rsi_armed=True)
    assert evaluate_bar(st, {**base, "rsi": 29}, {**base, "rsi": 32}, cfg, allow_entry=False) == []
    st = TickerState(rsi_armed=True)
    assert evaluate_bar(st, {**base, "rsi": 29}, {**base, "rsi": 32}, cfg, allow_entry=True)[0].stage == "B1"
    # 이미 B1 된 종목 → 대상 밖이어도 B2 골든크로스 매수
    st = TickerState(buy_stage=1, shares=10, avg_cost=90)
    o = evaluate_bar(st, {**base, "rsi": 40, "macd": 0.5}, {**base, "rsi": 38, "macd": -0.5}, cfg, allow_entry=False)
    assert o and o[0].stage == "B2"
    print("진입 제한 검증 OK")


if __name__ == "__main__":
    test_entry_gate()

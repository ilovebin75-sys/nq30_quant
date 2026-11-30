"""
일일 자동매매 러너 — 미국장 개장 직후 1회 실행
  (겨울 KST 23:35 / 서머타임 KST 22:35)

  python live.py                 # 페이퍼(기록만), 상태 저장
  python live.py --dry-run       # 신호만 출력, 상태 저장 안 함
  python live.py --broker kis    # 한국투자증권 '모의투자'
  python live.py --broker kis --real   # 실전 (충분히 검증 후)

환경변수(KIS): KIS_APP_KEY, KIS_APP_SECRET, KIS_ACCOUNT(계좌 앞 8자리), KIS_PRODUCT(기본 01)

동작: 전일까지 '확정된' 일봉으로 신호 판정 → 개장 직후 지정가 주문.
상태(단계·보유수량)는 state.json에 종목별로 저장되어 다음 날 이어서 판정.
"""
import argparse
import copy
import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

import pandas as pd

from indicators import add_indicators
from strategy import StrategyConfig, TickerState, evaluate_bar, apply_fill
from universe import nasdaq100, nasdaq_top, daily_top, apply_exclude
from data import download

STATE = "state.json"
# NQ30 실매매 전략 옵션 (StrategyConfig 기본값 위에 덮어씀)
#   2026-11-27: 단계별 손절 원복(-25%만) / 2026-11-28: 매수 수량 B1/B2/B3 = 1/4/6주 (이전 1/2/6)
#   (NQ60 은 nq60.py 의 NQ60_CFG 를 따로 쓰며 이 값의 영향을 받지 않음)
LIVE_CFG = dict(buy_qty=(1, 4, 6))


def load_state():
    if os.path.exists(STATE):
        return {t: TickerState.from_dict(d) for t, d in json.load(open(STATE, encoding="utf-8")).items()}
    return {}


def save_state(states):
    tmp = STATE + ".tmp"
    json.dump({t: s.to_dict() for t, s in states.items()}, open(tmp, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def other_active(paths) -> set:
    """다른 전략 장부(state json)에서 보유 중이거나 단계를 진행 중인 종목."""
    out = set()
    for p in paths:
        try:
            for t, v in json.load(open(p, encoding="utf-8")).items():
                if v.get("shares") or v.get("buy_stage") or v.get("sell_stage"):
                    out.add(t)
        except FileNotFoundError:
            pass
    return out


def init_arm(rsi: pd.Series, cfg) -> bool:
    armed = False
    for v in rsi.dropna():
        if v > cfg.rsi_arm:
            armed = True
        elif v <= cfg.rsi_buy:
            armed = False
    return armed


def compute_plan(states, data, entry, blocked, cfg, buffer, cutoff, sell_buffer=None, require_day=None,
                 max_buy_tickers=None):
    """
    종목별 '확정된 마지막 봉'으로 신호를 판정해 주문 계획을 만든다 (live.py·아침 리포트 공용).
    cutoff: 이 날짜 '미만'의 봉만 사용 (밤 실행 = 뉴욕 오늘 → 진행 중인 오늘 봉 제외,
            아침 리포트 = 뉴욕 장 마감 후라 오늘 봉까지 포함)
    require_day: 지정하면 마지막 봉 날짜가 이 날짜인 종목만 판정 (LOC 방식: 오늘 장중 봉이 있어야 함)
    buffer: 매수 지정가(LOC 상한) 여유폭, sell_buffer: 매도 지정가 여유폭 (없으면 buffer)
    max_buy_tickers: 하루 신규 진입(B1) 종목 수 상한 (None/0 이면 제한 없음). B2·B3·매도는 제한 없음.
            넘으면 시가총액 큰 순으로 선택, 밀려난 종목은 단계를 되돌려 다음 신호를 다시 기다린다.
    states 는 단계가 갱신된다(저장 여부는 호출자가 결정). 반환: (plan, before)
    """
    plan, before = [], {}
    for t, raw in data.items():
        if t in blocked:
            continue
        df = add_indicators(raw, cfg)
        df = df[df.index.date < cutoff]
        if len(df) < 2:
            continue
        if require_day is not None and df.index[-1].date() != require_day:
            print(f"[data] {t} 오늘({require_day}) 장중 데이터 없음 → 건너뜀")
            continue
        cur, prev = df.iloc[-1], df.iloc[-2]
        d = str(df.index[-1].date())
        st = states.get(t)
        if st is None:
            st = TickerState(rsi_armed=init_arm(df["rsi"].iloc[:-1], cfg))
            states[t] = st
        elif st.buy_stage == 0 and st.shares == 0 and st.last_date != str(df.index[-2].date()):
            st.rsi_armed = init_arm(df["rsi"].iloc[:-1], cfg)   # 한동안 대상 밖이었던 종목은 RSI 상태 재계산
        if st.last_date == d:
            continue                                  # 이미 처리한 봉
        before[t] = copy.deepcopy(st)
        orders = evaluate_bar(st, cur.to_dict(), prev.to_dict(), cfg, allow_entry=(t in entry))
        st.last_date = d
        for o in orders:
            sb = buffer if sell_buffer is None else sell_buffer
            px = o.ref_close * (1 + buffer if o.side == "BUY" else 1 - sb)
            plan.append((t, o, px, d))
    if max_buy_tickers:
        plan = limit_buy_tickers(plan, before, states, int(max_buy_tickers))
    return plan, before


def cap_rank():
    """시가총액 큰 순 순위 {종목: 0,1,2..}. universe_today.json 의 caps → top 순서 → 내장 순위(CURRENT_BY_CAP)."""
    order = []
    try:
        u = json.load(open("universe_today.json", encoding="utf-8"))
        caps = u.get("caps") or {}
        order = sorted(caps, key=lambda t: -float(caps[t] or 0)) + list(u.get("top") or [])
    except Exception:
        pass
    from universe import CURRENT_BY_CAP
    order = list(dict.fromkeys(order + list(CURRENT_BY_CAP)))
    return {t: i for i, t in enumerate(order)}


def limit_buy_tickers(plan, before, states, n, rank=None):
    """신규 진입(B1) 종목을 하루 n개로 제한. B2·B3(진행 중 종목)와 매도는 제한 없음.
    n개를 넘으면 시가총액 큰 종목부터 n개만 매수, 나머지는 단계를 되돌린다(오늘 봉은 처리한 것으로 표시)."""
    b1 = list(dict.fromkeys(t for t, o, *_ in plan if o.side == "BUY" and o.stage == "B1"))
    if len(b1) <= n:
        return plan
    rank = rank if rank is not None else cap_rank()
    order = sorted(b1, key=lambda t: (rank.get(t, 10 ** 6), t))
    keep, drop = set(order[:n]), order[n:]
    for t in drop:
        d = next(x[3] for x in plan if x[0] == t)
        states[t] = copy.deepcopy(before[t])
        states[t].last_date = d
        print(f"[limit] 신규 B1 하루 {n}종목 제한 → {t} 보류(시총 순위 밖), 단계 되돌림")
    print(f"[limit] 오늘 신규 B1 매수: {order[:n]} (시가총액 큰 순) / 보류: {drop}")
    return [x for x in plan if not (x[1].side == "BUY" and x[1].stage == "B1" and x[0] not in keep)]


def market_trading_now(now_ny) -> bool:
    """지금 미국장이 실제로 거래 중인지 (조기폐장일 대비): SPY 1분봉 마지막 시각이 최근 20분 이내"""
    try:
        import yfinance as yf
        h = yf.Ticker("SPY").history(period="1d", interval="1m")
        if not len(h):
            return False
        last = h.index[-1].tz_convert("America/New_York")
        return last.date() == now_ny.date() and (now_ny - last.to_pydatetime()).total_seconds() < 1200
    except Exception as e:
        print(f"[auto] 장중 여부 확인 실패({e}) → 안전하게 종료")
        return False


# NYSE·나스닥 조기폐장(13:00 ET) — exchange_calendars 가 없을 때 쓰는 표 (nyse.com 공지, 2026-11-27 확인)
EARLY_CLOSE = {"2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"}


def session_close_ny(now_ny):
    """오늘 미국장 폐장 시각(뉴욕). exchange_calendars 가 있으면 그것, 없으면 조기폐장 표 → 기본 16:00."""
    d = now_ny.date()
    try:
        import exchange_calendars as xc
        cal = xc.get_calendar("XNYS")
        if cal.is_session(d.isoformat()):
            return cal.session_close(d.isoformat()).tz_convert("America/New_York").to_pydatetime()
    except Exception:
        pass
    hm = (13, 0) if d.isoformat() in EARLY_CLOSE else (16, 0)
    return now_ny.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)


def us_market_open_today(now_ny) -> bool:
    """미국장 거래일 여부: exchange_calendars가 있으면 사용, 없으면 SPY 오늘 1분봉 존재 여부로 판단"""
    if now_ny.weekday() >= 5:
        return False
    try:
        import exchange_calendars as xc
        return bool(xc.get_calendar("XNYS").is_session(now_ny.date().isoformat()))
    except Exception:
        pass
    try:
        import yfinance as yf
        h = yf.Ticker("SPY").history(period="1d", interval="1m")
        return len(h) > 0 and h.index[-1].date() == now_ny.date()
    except Exception as e:
        print(f"[auto] 휴장 여부 확인 실패({e}) → 안전하게 종료")
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broker", default="paper", choices=["paper", "kiwoom", "kis"])
    ap.add_argument("--live", action="store_true", help="키움 실주문 (허용 토큰 필요). 없으면 미리보기만")
    ap.add_argument("--auto", action="store_true",
                    help="자동 실행용: 실행 시간대·거래일에만 실행, 허용 토큰이 있으면 실주문")
    ap.add_argument("--mode", choices=["loc_close", "next_open"], default=None,
                    help="loc_close = 장 마감 직전 판단·종가 LOC 매수(기본), next_open = 다음날 시가 지정가")
    ap.add_argument("--real", action="store_true", help="KIS 실전계좌")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--buffer", type=float, default=0.01, help="지정가 여유폭(기본 1%%)")
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--top", type=int, default=30, help="시총 상위 N종목 (기본 30, 100이면 전체)")
    ap.add_argument("--static-top", action="store_true", help="매일 갱신 대신 내장 순위 사용")
    ap.add_argument("--exclude", nargs="*", default=[], help="추가로 제외할 종목")
    a = ap.parse_args()

    from kiwoom_broker import load_cfg as _load_kcfg
    kcfg = _load_kcfg()
    mode = a.mode or kcfg.get("exec_mode", "loc_close")
    if a.auto:
        now_ny = dt.datetime.now(ZoneInfo("America/New_York"))
        print(f"\n===== 자동 실행 {dt.datetime.now():%Y-%m-%d %H:%M} (뉴욕 {now_ny:%m-%d %H:%M}) · {mode} =====")
        if mode == "loc_close":
            # 2026-11-27: 고정 15:31~15:50 대신 '폐장 N분 전' (run_before_close_min, 조기폐장일 자동 반영)
            before = int(kcfg.get("run_before_close_min", 25))
            close = session_close_ny(now_ny)
            target = close - dt.timedelta(minutes=before)
            win = ((target - dt.timedelta(minutes=3)).time(), (target + dt.timedelta(minutes=10)).time())
            label = f"폐장({close:%H:%M}) {before}분 전"
        else:
            win, label = (dt.time(9, 31), dt.time(10, 30)), "개장 직후"
        if not (win[0] <= now_ny.time() <= win[1]):
            print(f"[auto] 실행 시간대(뉴욕 {win[0]:%H:%M}~{win[1]:%H:%M}, {label})가 아님 → 종료")
            return
        print(f"[auto] 실행 시간대 확인: 뉴욕 {now_ny:%H:%M} ({label})")
        if not us_market_open_today(now_ny):
            print("[auto] 오늘은 미국장 휴장 → 종료")
            return
        if mode == "loc_close" and not market_trading_now(now_ny):
            print("[auto] 지금 장이 열려 있지 않음(조기 폐장 등) → 종료")
            return
        a.broker = "kiwoom"
        from kiwoom_broker import load_cfg, arm_ok
        from pathlib import Path
        f = Path(load_cfg()["arm_file"]).expanduser()
        a.live = arm_ok(f.read_text() if f.exists() else None, now_ny.date())
        print(f"[auto] 허용 토큰 {'있음 → 실주문' if a.live else '없음 → 미리보기만'}")

    cfg = StrategyConfig(**LIVE_CFG)   # 백테스트로 정한 옵션을 여기에 동일하게 반영
    states = load_state()
    # 신규 진입(1단계) 가능 종목 = 오늘의 시총 상위 N
    if a.tickers:
        entry = a.tickers
    elif a.static_top:
        entry = nasdaq_top(a.top)
    else:
        entry = daily_top(a.top, exclude=a.exclude)
    entry = set(apply_exclude(entry, a.exclude))
    # 진행 중 종목(1단계 이상 매수했거나 보유 중)은 순위와 관계없이 2·3단계·매도 계속
    active = [t for t, s in states.items() if s.shares > 0 or s.buy_stage > 0]
    # 2026-11-27: 다른 전략(예: NQ60)이 진행 중인 종목은 신규 진입·관리 대상에서 뺀다 (설정 exclude_active_from)
    other = other_active(kcfg.get("exclude_active_from") or [])
    if other & entry:
        print(f"[universe] 다른 전략이 진행 중이라 제외: {sorted(other & entry)}")
    entry -= other
    both = sorted(other & set(active))
    if both:
        print(f"[universe] ⚠ 두 전략 장부에 모두 진행 중: {both} — 이 전략에서도 계속 관리 (확인 필요)")
    tickers = apply_exclude(list(dict.fromkeys(sorted(entry) + active)), a.exclude)
    outside = [t for t in active if t not in entry]
    if outside:
        print(f"[universe] 상위 {a.top} 밖이지만 진행 중이라 계속 관리: {outside}")

    blocked = set()
    if a.broker == "kiwoom":
        from kiwoom_broker import KiwoomBroker, Blocked
        try:
            broker = KiwoomBroker(live=a.live and not a.dry_run)
            blocked = broker.reconcile(states, tickers)
        except Blocked as e:
            print(f"[kiwoom] ⛔ 전체 정지: {e}")
            return
        print(f"[kiwoom] 모드: {'★ 실주문' if broker.live else '미리보기(주문 안 나감)'}")
    elif a.broker == "kis" and not a.dry_run:
        from broker import KISBroker
        broker = KISBroker(os.environ["KIS_APP_KEY"], os.environ["KIS_APP_SECRET"],
                           os.environ["KIS_ACCOUNT"], os.environ.get("KIS_PRODUCT", "01"), mock=not a.real)
    else:
        from broker import PaperBroker
        broker = PaperBroker()

    today_ny = dt.datetime.now(ZoneInfo("America/New_York")).date()
    data = download(tickers, period="1y")
    if mode == "loc_close":
        # 오늘 장중 봉(현재가 = 종가 근사)까지 포함해 판정 → 매수는 종가 LOC, 매도는 지정가
        loc_pct = float(kcfg.get("loc_limit_pct", 0.05))
        plan, before = compute_plan(states, data, entry, blocked, cfg, loc_pct,
                                    today_ny + dt.timedelta(days=1),
                                    sell_buffer=float(kcfg.get("sell_buffer", 0.01)), require_day=today_ny,
                                    max_buy_tickers=kcfg.get("max_new_b1_per_day"))
    else:
        plan, before = compute_plan(states, data, entry, blocked, cfg, a.buffer, today_ny,
                                    max_buy_tickers=kcfg.get("max_new_b1_per_day"))

    print(f"=== {today_ny} 주문 계획 {len(plan)}건 ({mode}) ===")
    for t, o, px, d in plan:
        otype = "loc" if (mode == "loc_close" and o.side == "BUY") else "limit"
        label = "LOC 상한" if otype == "loc" else "지정가"
        print(f"{t:6} {o.side:4} {o.stage} {o.qty:3}주  {label} {px:,.2f}  (현재가 {o.ref_close:,.2f}, {o.reason})")
        if a.dry_run:
            continue
        if a.broker == "kiwoom":
            res = broker.place(t, o.side, o.qty, px, key=f"{d}:{t}:{o.stage}", reason=o.reason, order_type=otype)
            if not res.get("ok") and broker.live:
                # 접수 안 된 주문은 단계도 되돌림 (체결 반영은 다음 실행 때 키움 잔고로)
                states[t] = before[t]
                states[t].last_date = d
                print(f"  ! {t} {o.stage} 미접수({res.get('status')}) → 단계 되돌림")
            continue
        res = broker.place(t, o.side, o.qty, px, tag=o.stage)
        if res.get("ok"):
            apply_fill(states[t], o.side, o.qty, px)   # 체결 가정(지정가 여유폭으로 체결 유도)
        else:
            print(f"  ! 주문 실패: {t} {o.stage} — 증권사 앱에서 확인 필요")

    save_ok = (a.broker == "kiwoom" and broker.live) or (a.broker != "kiwoom" and not a.dry_run)
    if save_ok:
        save_state(states)
    elif a.broker == "kiwoom":
        print("\n(미리보기 모드라 state.json 은 저장하지 않음)")
    pos = {t: (s.shares, s.buy_stage, s.sell_stage) for t, s in states.items() if s.shares or s.buy_stage}
    print("\n진행 중 종목 (보유주식, 매수단계, 매도단계):")
    for t, v in sorted(pos.items()):
        print(f"  {t:6} {v}")


if __name__ == "__main__":
    main()

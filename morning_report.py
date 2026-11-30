"""
아침 리포트 — 어제(뉴욕) 종가로 확정된 '오늘 밤 매매 예정'과 필요한 달러를 메일·텔레그램으로 보냄
  python3 morning_report.py            # 화면에만 출력
  python3 morning_report.py --send     # 메일 + 텔레그램 발송 — 실주문 모드(허용 토큰 유효)일 때만
  python3 morning_report.py --send --force   # 테스트: 토큰 없어도 발송
읽기 전용: 주문을 내지 않고 state.json·저널도 바꾸지 않음.
메일/텔레그램 설정: ~/stock_quant/qt_mail.json, ~/stock_quant/qt_telegram.json (QQQM 프로그램과 공유)
"""
import argparse
import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from strategy import StrategyConfig
from universe import daily_top, apply_exclude
from data import download
from live import load_state, compute_plan

NY = ZoneInfo("America/New_York")
QT_ROOT = Path("~/stock_quant").expanduser()
STAGE_KO = {"B1": "매수1", "B2": "매수2", "B3": "매수3", "S1": "매도1", "S2": "매도2", "S3": "매도3",
            "STOP": "손절", "BRK": "이탈전량"}


def money(v):
    return f"${v:,.0f}"


def arm_line(status, warn_days=2):
    """허용 토큰 만료 안내 (QQQM 리포트와 같은 문구)"""
    renew = "  갱신: echo I_ACCEPT_REAL_ORDERS_UNTIL_$(TZ=America/New_York date -v+7d +%Y%m%d) > ~/nq30_quant/nq30_arm.txt"
    st, n = status["state"], status["days_left"]
    if st == "ok":
        line = f"[허용 토큰] 만료까지 {n}일 남음 ({status['until']} 뉴욕 날짜까지)"
        return line + ("\n  ⚠ 곧 만료됩니다. 만료되면 자동 주문이 나가지 않습니다.\n" + renew if n <= warn_days else ""), n <= warn_days
    if st == "daily":
        return "[허용 토큰] 오늘(뉴욕 날짜)까지만 유효 ⚠ 만료되면 자동 주문이 나가지 않습니다.\n" + renew, True
    if st == "expired":
        return f"[허용 토큰] ⚠ 만료됨({status['until']}) - 자동 주문이 나가지 않습니다.\n" + renew, True
    if st == "invalid":
        return "[허용 토큰] ⚠ 형식/기간이 올바르지 않음 - 자동 주문이 나가지 않습니다.\n" + renew, True
    return "[허용 토큰] ⚠ 없음 - 자동 주문이 나가지 않습니다.\n" + renew, True


def live_mode_on():
    """허용 토큰이 유효하고 STOP 이 없으면 True (= 실주문을 시작한 상태)"""
    try:
        from kiwoom_broker import load_cfg, arm_ok, stop_on
        c = load_cfg()
        f = Path(c["arm_file"])
        tok = f.read_text().strip() if f.exists() else None
        return arm_ok(tok, (dt.datetime.now(NY) + dt.timedelta(hours=12)).date()) and not stop_on(c)
    except Exception:
        return False


def build_report(buffer=0.01):
    from live import LIVE_CFG
    cfg = StrategyConfig(**LIVE_CFG)
    now_ny = dt.datetime.now(NY)
    lines, warn = [], False
    # 뉴욕 장 마감(16:00) 이후면 오늘 봉까지 확정 → 오늘 밤(한국) 주문에 쓰일 봉
    closed_day = now_ny.date() if now_ny.time() >= dt.time(16, 15) else now_ny.date() - dt.timedelta(days=1)
    cutoff = closed_day + dt.timedelta(days=1)

    states = load_state()
    entry = set(apply_exclude(daily_top(30)))
    active = [t for t, s in states.items() if s.shares > 0 or s.buy_stage > 0]
    tickers = apply_exclude(list(dict.fromkeys(sorted(entry) + active)))

    # 키움: 잔고·주문가능 달러 (읽기 전용)
    cash, blocked, mode = None, set(), "확인 불가"
    orderable = reserve = None
    try:
        from kiwoom_broker import KiwoomBroker, load_cfg, arm_ok, stop_on
        kcfg = load_cfg()
        kb = KiwoomBroker(live=False)
        blocked = kb.reconcile(states, tickers)
        cash = kb.cash_left
        orderable, reserve = kb.orderable, kb.reserve
        lines.extend(kb.notes)
        f = Path(kcfg["arm_file"])
        token = f.read_text().strip() if f.exists() else None
        nxt = (now_ny + dt.timedelta(hours=12)).date()        # 오늘 밤(뉴욕 다음 개장일) 기준
        if stop_on(kcfg):
            mode = "⛔ 긴급정지(STOP) — 오늘 밤 주문 없음"; warn = True
        elif arm_ok(token, nxt):
            mode = f"실주문 ({token.split('_')[-1]}까지)"
        else:
            mode = "미리보기 (허용 토큰 없음/만료 → 주문 안 나감)"
        sell_on = kcfg.get("sell_cli_verified") is True
    except Exception as e:
        lines.append(f"⚠ 키움 조회 실패: {e}")
        warn, sell_on = True, None

    import copy
    held_before = {t: copy.deepcopy(s) for t, s in states.items() if s.shares or s.buy_stage}
    data = download(tickers, period="1y")
    last_bar = max((df.index[-1].date() for df in data.values()), default=None)
    try:
        exec_mode = kcfg.get("exec_mode", "loc_close")
    except NameError:
        exec_mode = "loc_close"

    if exec_mode == "loc_close":
        # 주문은 뉴욕 15:35(한국 새벽)에 이미 나갔음 → 저널에서 그 결과를 보여줌
        from kiwoom_broker import latest_by_key
        today_rows = [r for r in latest_by_key().values()
                      if r.get("ny_day") == closed_day.isoformat() and r.get("state") not in ("RESERVED", "MANUAL_SYNC")]
        buys = [r for r in today_rows if r["side"] == "BUY"]
        sells = [r for r in today_rows if r["side"] == "SELL"]
        need = sum(r["qty"] * r["price"] for r in buys if r["state"] == "ACKED")
        missed, _ = compute_plan(copy.deepcopy(states), data, entry, blocked, cfg, buffer, cutoff)
        lines.insert(0, f"기준: 뉴욕 {closed_day} 15:35 장 마감 직전 판단 → 종가 LOC 매수 / 지정가 매도")
        if last_bar != closed_day:
            lines.append(f"ℹ {closed_day} 은 거래일이 아니었음(휴장) — 새벽 주문 없음")
        elif missed:
            lines.append(f"⚠ 새벽 실행이 {closed_day} 봉을 처리하지 않았음 (맥 잠자기/종료?) — 놓친 신호: "
                         + ", ".join(f"{t} {o.stage}" for t, o, px, d in missed))
            warn = True
        lines.append(f"실행 모드: {mode}")
        if sell_on is False:
            lines.append("매도 실주문: 꺼짐 (sell_cli_verified=false → 매도·손절은 미리보기만)")

        def stage_of(r):
            return STAGE_KO.get(r["key"].split(":")[-1], r["key"].split(":")[-1])
        st_ko = {"ACKED": "접수", "REJECTED": "거절", "UNKNOWN": "⚠접수불명", "SKIPPED": "건너뜀", "PREVIEW": "미리보기"}
        lines.append("")
        lines.append(f"■ 매수 주문 {len(buys)}건 (뉴욕 {closed_day})")
        for r in buys:
            why = f" — {r.get('reason')}" if r["state"] == "SKIPPED" else ""
            kind = "종가 LOC 상한" if r.get("order_type") == "loc" else "지정가"
            lines.append(f"  {r['ticker']:5} {stage_of(r)} {r['qty']}주 × {kind} ${r['price']:,.2f} → {st_ko.get(r['state'], r['state'])}{why}")
        if not buys:
            lines.append("  없음")
        lines.append("  (LOC는 종가가 상한 이하면 종가로 체결, 지정가는 그 가격 이하로 거래되면 체결. 체결 결과는 다음 실행 때 잔고로 반영)")
        lines.append("")
        lines.append(f"■ 매도 주문 {len(sells)}건 (뉴욕 {closed_day})")
        for r in sells:
            lines.append(f"  {r['ticker']:5} {stage_of(r)} {r['qty']}주 × 지정가 ${r['price']:,.2f} → {st_ko.get(r['state'], r['state'])}")
        if not sells:
            lines.append("  없음")
        lines.append("")
        lines.append("■ 자금")
        if cash is not None:
            lines.append(f"  현재 주문가능 USD:      {money(orderable)}")
            lines.append(f"  QQQM 몫으로 남겨둠:     -{money(reserve)}")
            lines.append(f"  이 전략 사용 가능:      {money(cash)}")
            lines.append("  (QQQM 몫은 kiwoom_config.json 의 reserve_usd 로 조정)")
        nxt_ny = closed_day + dt.timedelta(days=3 if closed_day.weekday() == 4 else 1)
        lines.append(f"  다음 실행: 뉴욕 {nxt_ny} 15:35 (한국 다음날 새벽 05:35, 서머타임 04:35)")
    else:
        plan, _ = compute_plan(states, data, entry, blocked, cfg, buffer, cutoff,
                               max_buy_tickers=__import__("kiwoom_broker").load_cfg().get("max_new_b1_per_day"))
        buys = [(t, o, px) for t, o, px, d in plan if o.side == "BUY"]
        sells = [(t, o, px) for t, o, px, d in plan if o.side == "SELL"]
        need = sum(o.qty * px for t, o, px in buys)
        lines.insert(0, f"기준: 뉴욕 {last_bar} 종가 확정 → 오늘 밤 23:35(서머타임 22:35) 주문 예정")
        if last_bar != closed_day:
            lines.append(f"⚠ {closed_day} 종가 데이터가 아직 없음(휴장일이거나 데이터 지연) — 아래는 {last_bar} 기준")
        lines.append(f"실행 모드: {mode}")
        if sell_on is False:
            lines.append("매도 실주문: 꺼짐 (sell_cli_verified=false → 매도·손절은 미리보기만)")
        lines.append("")
        lines.append(f"■ 오늘 밤 매수 예정 {len(buys)}건")
        for t, o, px in buys:
            lines.append(f"  {t:5} {STAGE_KO[o.stage]} {o.qty}주 × 지정가 ${px:,.2f} (종가 ${o.ref_close:,.2f}) = {money(o.qty * px)}")
        if not buys:
            lines.append("  없음")
        lines.append("")
        lines.append("■ 필요 금액")
        lines.append(f"  매수 합계(지정가 기준): {money(need)}")
        if cash is not None:
            lines.append(f"  현재 주문가능 USD:      {money(orderable)}")
            lines.append(f"  QQQM 몫으로 남겨둠:     -{money(reserve)}")
            lines.append(f"  이 전략 사용 가능:      {money(cash)}")
            short = need - cash
            if short > 0:
                lines.append(f"  ▶ 부족: {money(short)} — 오늘 밤 23:30 전까지 입금 필요 (부족하면 그 주문만 건너뜀)")
                warn = True
            else:
                lines.append("  ▶ 충분 (추가 입금 불필요)")
            lines.append("  (QQQM 몫은 kiwoom_config.json 의 reserve_usd 로 조정)")
        lines.append("")
        lines.append(f"■ 오늘 밤 매도 예정 {len(sells)}건")
        for t, o, px in sells:
            lines.append(f"  {t:5} {STAGE_KO.get(o.stage, o.stage)} {o.qty}주 × 지정가 ${px:,.2f} ({o.reason})")
        if not sells:
            lines.append("  없음")

    # 진행 중 종목 + 다음 단계까지 가면 필요한 금액
    closes = {t: float(df["Close"].iloc[-1]) for t, df in data.items()}
    held = list(held_before.items())                     # 오늘 밤 주문 전 상태
    lines.append("")
    lines.append(f"■ 진행 중 종목 {len(held)}개" + (" (장부 기준, 새벽 체결분은 다음 실행 때 반영)" if exec_mode == "loc_close" else " (오늘 밤 주문 전 기준)"))
    wait_need = 0.0
    for t, s in sorted(held):
        c = closes.get(t)
        nxt = ""
        if s.sell_stage == 0 and s.buy_stage in (1, 2) and c:
            from strategy import buy_qty_for
            q = buy_qty_for(cfg, s.buy_stage, c)
            wait_need += q * c
            nxt = f" / 다음 매수{s.buy_stage + 1} {q}주 ≈ {money(q * c)}"
        pl = f" 평가 {money((c - s.avg_cost) * s.shares)}" if c and s.shares else ""
        lines.append(f"  {t:5} {s.shares}주 매수{s.buy_stage}단계 매도{s.sell_stage}단계{pl}{nxt}")
    if not held:
        lines.append("  없음")
    if wait_need:
        lines.append(f"  다음 매수 단계 대기 금액 합계(최근 종가 기준): {money(wait_need)}")
        if cash is not None and cash < wait_need:
            lines.append(f"  ⚠ 사용 가능 {money(cash)} < 대기 금액 {money(wait_need)} — 다음 단계 신호 때 현금 부족으로 건너뛸 수 있음 (입금 권장)")
            warn = True
    if blocked:
        lines.append(f"⚠ 정지 종목(장부≠키움): {sorted(blocked)}")
        warn = True

    # 마지막 줄: 허용 토큰 만료 안내 (QQQM 리포트와 같은 형식, 뉴욕 오늘 날짜 기준)
    try:
        from kiwoom_broker import load_cfg, arm_status
        f = Path(load_cfg()["arm_file"])
        tok = f.read_text().strip() if f.exists() else None
        aline, abad = arm_line(arm_status(tok, now_ny.date()))
    except Exception as e:
        aline, abad = f"[허용 토큰] 확인 실패: {e}", True
    lines.append("")
    lines.append(aline)
    warn = warn or abad

    day = closed_day.isoformat()
    if exec_mode == "loc_close":
        subject = f"[NQ30] 새벽 주문 결과 {day} · 매수 {len(buys)}건 {money(need)}" + (" ⚠ 확인 필요" if warn else "")
    else:
        subject = f"[NQ30] 오늘 밤 매매 예정 {day} · 매수 {len(buys)}건 {money(need)}" + (" ⚠ 확인 필요" if warn else "")
    return subject, "\n".join(lines)


def send_all(subject, body):
    sys.path.insert(0, str(QT_ROOT))
    ok = True
    try:
        from qt.mail_report import load_mail_cfg, send
        send(load_mail_cfg(), subject, body)
        print("메일 발송 완료")
    except Exception as e:
        print(f"메일 발송 실패: {type(e).__name__}: {e}", file=sys.stderr)
        ok = False
    try:
        from qt import notify_telegram as tg
        c = tg.load_tg_cfg()
        if c is not None:
            tg.send(c, subject + "\n\n" + body)
            print("텔레그램 발송 완료")
    except Exception as e:
        print(f"텔레그램 발송 실패: {type(e).__name__}: {e}", file=sys.stderr)
        ok = False
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true", help="메일 + 텔레그램 발송")
    ap.add_argument("--force", action="store_true", help="실주문 전이라도 발송 (테스트용)")
    ap.add_argument("--buffer", type=float, default=0.01)
    a = ap.parse_args()
    print(f"\n===== 아침 리포트 {dt.datetime.now():%Y-%m-%d %H:%M} =====")
    try:
        subject, body = build_report(a.buffer)
    except Exception as e:
        subject, body = "[NQ30] 아침 리포트 생성 실패 ⚠", f"리포트를 만들지 못했습니다: {type(e).__name__}: {e}"
    print(subject + "\n\n" + body)
    if a.send:
        if not a.force and not live_mode_on():
            print("\n[발송 안 함] 아직 실주문 전(허용 토큰 없음/만료)이라 메일·텔레그램은 보내지 않음. 테스트는 --force")
            return
        if a.force and not live_mode_on():
            subject = "[테스트] " + subject
        sys.exit(0 if send_all(subject, body) else 1)


if __name__ == "__main__":
    main()

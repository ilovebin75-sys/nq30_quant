"""
키움 REST(kiwoomcli) 주문 모듈 — 기존 QQQM 자동매매(qt/core)의 방식을 그대로 따름.

  · 주문 전송은 kiwoomcli 'overseas orders buy|sell' 호출 한 곳뿐 (--confirm 붙을 때만 실주문)
  · 실주문 조건: --live + 허용 토큰(nq30_arm.txt) + STOP 파일 없음
  · 매도 실주문은 kiwoom_config.json 의 sell_cli_verified=true 일 때만 (미리보기 확인 후 켜기)
  · 주문 저널(kiwoom_journal.jsonl): 같은 (봉 날짜, 종목, 단계)는 두 번 보내지 않음
    접수 여부 불명(UNKNOWN)이 남은 종목은 사람이 확인할 때까지 그 종목만 정지
  · 매 실행 시작 시 키움 잔고와 장부(state.json) 대조 → 어긋나면 그 종목만 정지
  · 주문당 금액 한도, 주문가능 현금(USD) 합산 검사
"""
import json
import os
import re
import shutil
import subprocess
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
HERE = Path(__file__).resolve().parent
CONFIG = HERE / "kiwoom_config.json"
JOURNAL = HERE / "kiwoom_journal.jsonl"
DEFAULT_CFG = {
    "profile": "quant_bin",                 # 기존 QQQM 프로그램과 같은 키움 프로필
    "exchange": "NASDAQ",                   # 상위 30은 모두 나스닥 상장
    "arm_file": "nq30_arm.txt",             # 상대경로 = 프로그램 폴더 기준
    "stop_files": ["~/stock_quant/STOP", "STOP"],   # 어느 하나라도 있으면 전체 정지
    "max_order_notional_usd": 30000,        # 주문 1건(가격 x 수량) 한도
    "reserve_usd": 1000,                    # 주문가능 USD 중 이 금액은 쓰지 않음 (QQQM 프로그램 몫)
    "exec_mode": "loc_close",               # loc_close = 뉴욕 15:35 판단·종가 LOC 매수 / next_open = 다음날 09:35 지정가
    "loc_limit_pct": 0.05,                  # LOC 매수 상한 = 현재가 x (1+이 값). 종가가 상한 이하면 종가로 체결
    "sell_buffer": 0.01,                    # 매도 지정가 = 현재가(종가) x (1-이 값)
    "order_cli_verified": True,             # 매수: 기존 프로그램에서 실계좌 검증됨
    "sell_cli_verified": False,             # 매도: 미리보기 확인 후 직접 true 로
    "avg_cost_field": "frgn_stk_book_uv",
    "timeout_sec": 45,
}
ACK_OK = ("0", "0000")


class Blocked(Exception):
    pass


def _path(p):
    q = Path(p).expanduser()
    return q if q.is_absolute() else HERE / q


def load_cfg():
    if not CONFIG.exists():
        CONFIG.write_text(json.dumps(DEFAULT_CFG, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[kiwoom] 설정 파일 생성: {CONFIG.name} (주문당 한도 등 확인하세요)")
    c = dict(DEFAULT_CFG)
    c.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    # 예전 설정의 다운로드 폴더 절대경로 → 지금 프로그램 폴더 기준으로
    if "Downloads/nasdaq_quant" in str(c.get("arm_file", "")) and "Downloads" not in str(HERE):
        c["arm_file"] = "nq30_arm.txt"
    c["stop_files"] = [("STOP" if str(p).endswith("nasdaq_quant/STOP") and "Downloads" not in str(HERE) else p)
                       for p in c.get("stop_files", [])]
    c["arm_file"] = str(_path(c["arm_file"]))
    c["stop_files"] = [str(_path(p)) for p in c["stop_files"]]
    return c


# ── 허용 토큰 / 긴급정지 (qt/core/safety.py 와 같은 형식) ──
def arm_ok(token, today):
    m = re.fullmatch(r"I_ACCEPT_REAL_ORDERS_(UNTIL_)?(\d{8})", (token or "").strip())
    if not m:
        return False
    d = dt.datetime.strptime(m.group(2), "%Y%m%d").date()
    return (today <= d <= today + dt.timedelta(days=31)) if m.group(1) else d == today


def arm_status(token, today):
    """qt/core/safety.arm_status 와 같은 규칙. state: ok | daily | expired | invalid | none"""
    if not token:
        return {"state": "none", "days_left": None, "until": None}
    m = re.fullmatch(r"I_ACCEPT_REAL_ORDERS_(UNTIL_)?(\d{8})", str(token).strip())
    if not m:
        return {"state": "invalid", "days_left": None, "until": None}
    try:
        d = dt.datetime.strptime(m.group(2), "%Y%m%d").date()
    except ValueError:
        return {"state": "invalid", "days_left": None, "until": None}
    if d < today:
        return {"state": "expired", "days_left": (d - today).days, "until": d.isoformat()}
    if m.group(1):
        if d > today + dt.timedelta(days=31):
            return {"state": "invalid", "days_left": None, "until": d.isoformat()}
        return {"state": "ok", "days_left": (d - today).days, "until": d.isoformat()}
    return {"state": "daily" if d == today else "invalid", "days_left": 0, "until": d.isoformat()}


def stop_on(cfg):
    return [p for p in cfg["stop_files"] if Path(p).exists()]


def classify_ack(body):
    if not isinstance(body, dict) or body.get("unparseable"):
        return "UNKNOWN", None
    code, no = str(body.get("return_code")), str(body.get("ord_no", "")).strip()
    if code in ACK_OK and re.fullmatch(r"\d{6,20}", no):
        return "ACKED", no
    if code in ACK_OK:
        return "UNKNOWN", None
    if "return_code" in body and code not in ("None", ""):
        return "REJECTED", None
    return "UNKNOWN", None


# ── 저널 ──
def journal_rows():
    if not JOURNAL.exists():
        return []
    return [json.loads(l) for l in JOURNAL.read_text(encoding="utf-8").splitlines() if l.strip()]


def journal_add(row):
    row["ts"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with open(JOURNAL, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def latest_by_key():
    out = {}
    for r in journal_rows():
        out[r["key"]] = r
    return out


class KiwoomBroker:
    def __init__(self, live: bool):
        self.cfg = load_cfg()
        self.live = live
        exe = shutil.which("kiwoomcli") or str(Path("~/.local/bin/kiwoomcli").expanduser())
        if not Path(exe).exists():
            raise Blocked("KIWOOMCLI_NOT_FOUND (기존 QQQM 프로그램과 같은 PC에서 실행하세요)")
        self.exe = exe
        today = dt.datetime.now(NY).date()
        if live:
            stops = stop_on(self.cfg)
            if stops:
                raise Blocked(f"긴급정지 파일 있음: {stops}")
            f = Path(self.cfg["arm_file"]).expanduser()
            if not arm_ok(f.read_text() if f.exists() else None, today):
                raise Blocked(f"실주문 허용 토큰 없음/만료: {f}")
        self.cash_left = None
        self.notes = []

    # ── 조회 (읽기 전용) ──
    def _cli(self, *args):
        cmd = [self.exe, "overseas", *args, "--profile", self.cfg["profile"], "--format", "json"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=self.cfg["timeout_sec"])
        if r.returncode != 0:
            raise Blocked("CLI_FAILED_" + "_".join(args[:2]) + f": {r.stderr[-200:]}")
        p = json.loads(r.stdout)
        if str(p.get("return_code")) != "0":
            raise Blocked("CLI_BAD_RETURN_CODE_" + "_".join(args[:2]))
        return p

    def balances(self):
        """{종목: {'qty': 현재보유(poss_qty), 'sellable': 매도가능, 'avg': 평균단가}}"""
        out = {}
        for x in self._cli("accounts", "balance").get("result_list", []):
            sym = str(x.get("stk_cd", "")).strip().upper()
            if not sym:
                continue
            try:
                out[sym] = {"qty": int(float(x.get("poss_qty") or 0)),
                            "sellable": int(float(x.get("sell_alowq") or 0)),
                            "avg": float(str(x.get(self.cfg["avg_cost_field"]) or 0).replace(",", ""))}
            except ValueError:
                raise Blocked(f"BALANCE_ROW_UNPARSEABLE_{sym}")
        return out

    def orderable_usd(self):
        usd = [x for x in self._cli("accounts", "cash").get("result_list", []) if x.get("crnc_code") == "USD"]
        if len(usd) != 1:
            raise Blocked("USD_CASH_ROW_NOT_UNIQUE")
        return float(str(usd[0].get("fc_ord_alowa")).replace(",", ""))

    # ── 장부 대조 ──
    def reconcile(self, states, universe):
        write = self.live
        self.notes = []
        """
        키움 잔고를 기준으로 장부를 맞춘다. 정지할 종목 집합을 돌려준다.
          · 직전 실행에서 주문을 낸 종목: 체결 결과를 반영해 장부 수량/평단을 키움 값으로 갱신
          · 주문 없이 수량이 다른 종목: 정지 (수동 매매 등 — 사람이 확인)
          · 접수 불명(UNKNOWN) 주문이 남은 종목: 정지
        """
        from strategy import TickerState
        bal = self.balances()
        rows = latest_by_key()
        today = dt.datetime.now(NY).date().isoformat()
        sent, today_sent = {}, set()
        for r in rows.values():
            if r["state"] in ("ACKED", "UNKNOWN") and not r.get("reconciled"):
                if r.get("ny_day") == today and r["state"] == "ACKED":
                    today_sent.add(r["ticker"])          # 오늘 낸 주문은 아직 장중 → 내일 반영
                else:
                    sent.setdefault(r["ticker"], []).append(r)
        blocked = {}
        for t in set(universe) | set(states):
            if t in today_sent:
                continue
            st = states.get(t) or TickerState()
            b = bal.get(t, {"qty": 0, "sellable": 0, "avg": 0.0})
            unknown = [r for r in sent.get(t, []) if r["state"] == "UNKNOWN"]
            if unknown:
                blocked[t] = f"접수 불명 주문 {[(r['key']) for r in unknown]} — 키움 앱 주문내역 확인 후 저널 정리 필요"
                continue
            if t in sent:                                  # 직전 주문 결과 반영
                if b["qty"] != st.shares:
                    print(f"[kiwoom] {t} 체결 반영: 장부 {st.shares}주 → 키움 {b['qty']}주 (평단 {b['avg']:.2f})")
                st.shares, st.avg_cost = b["qty"], (b["avg"] if b["qty"] else 0.0)
                if st.shares == 0 and st.sell_stage > 0:
                    st.reset_cycle()
                states[t] = st
                if write:
                    for r in sent[t]:
                        journal_add({**r, "reconciled": True, "broker_qty_after": b["qty"]})
            elif b["qty"] < st.shares:
                # 키움 앱에서 직접 매도한 것으로 보고 장부를 키움 수량에 맞춤 (이 프로그램 주문은 없음)
                note = f"ℹ {t} 앱에서 직접 매도 확인 → 장부 {st.shares}주 → {b['qty']}주로 맞춤"
                st.shares = b["qty"]
                st.avg_cost = b["avg"] if b["qty"] else 0.0
                if st.shares == 0:
                    st.reset_cycle()
                    note += " (단계 초기화, 다음 1단계 신호부터 다시 시작)"
                states[t] = st
                self.notes.append(note)
                print(f"[kiwoom] {note}")
                if write:
                    journal_add(dict(key=f"manual:{dt.datetime.now(NY).date()}:{t}", ticker=t, side="SELL",
                                     qty=0, price=0, state="MANUAL_SYNC", reason=note, reconciled=True))
            elif b["qty"] > st.shares:
                blocked[t] = f"장부 {st.shares}주 < 키움 {b['qty']}주 (앱에서 직접 매수? — 확인 필요)"
        for t, why in blocked.items():
            print(f"[kiwoom] ⛔ {t} 정지: {why}")
        self.orderable = self.orderable_usd()
        self.reserve = float(self.cfg.get("reserve_usd", 0) or 0)
        self.cash_left = max(0.0, self.orderable - self.reserve)
        print(f"[kiwoom] 주문가능 USD: {self.orderable:,.2f} - QQQM 몫 {self.reserve:,.0f} = 이 전략 사용 가능 {self.cash_left:,.2f}")
        self._bal = bal
        return set(blocked)

    # ── 주문 ──
    def place(self, ticker, side, qty, price, key, reason="", order_type="limit"):
        cfg = self.cfg
        if key in latest_by_key():
            return {"ok": False, "status": "DUPLICATE_SKIPPED"}
        notional = price * qty
        if side == "BUY":
            if notional > cfg["max_order_notional_usd"]:
                return self._skip(key, ticker, side, qty, price, "주문당 한도 초과")
            if self.cash_left is not None and notional > self.cash_left:
                return self._skip(key, ticker, side, qty, price,
                                  f"현금 부족 (사용 가능 {self.cash_left:,.0f}, QQQM 몫 {self.reserve:,.0f} 제외)")
            if cfg["order_cli_verified"] is not True:
                return self._skip(key, ticker, side, qty, price, "매수 CLI 미검증")
        else:
            sellable = self._bal.get(ticker, {}).get("sellable", 0)
            if qty > sellable:                  # 2026-11-21: min(키움 매도가능, 단계 매도량)으로 줄여 주문
                if sellable <= 0:
                    return self._skip(key, ticker, side, qty, price, "매도가능 0주")
                print(f"    {ticker} 매도 {qty}주 → 매도가능 {sellable}주로 줄여 주문")
                qty = int(sellable)
        if side == "SELL":
            order_type = "limit"                # 키움 CLI 매도는 지정가만 지원
        argv = [self.exe, "overseas", "orders", "buy" if side == "BUY" else "sell",
                "--exchange", cfg["exchange"], "--code", ticker, "--qty", str(int(qty)),
                "--order-type", order_type, "--price", f"{price:.2f}",
                "--profile", cfg["profile"], "--format", "json"]
        if not self.live or (side == "SELL" and cfg["sell_cli_verified"] is not True):
            r = subprocess.run(argv, capture_output=True, text=True, timeout=cfg["timeout_sec"])
            tag = "미리보기" if self.live is False else "미리보기(매도 미검증 → 실주문 안 함)"
            print(f"    [{tag}] exit={r.returncode} {r.stdout.strip()[-300:]}")
            return {"ok": False, "status": "PREVIEW"}
        ny_day = dt.datetime.now(NY).date().isoformat()
        journal_add(dict(key=key, ticker=ticker, side=side, qty=qty, price=round(price, 2),
                         state="RESERVED", reason=reason, ny_day=ny_day, order_type=order_type))
        try:
            r = subprocess.run(argv + ["--confirm"], capture_output=True, text=True, timeout=cfg["timeout_sec"])
            try:
                body = json.loads(r.stdout)
            except ValueError:
                body = {"unparseable": True}
            state, no = classify_ack(body)
        except Exception as e:                                  # 타임아웃 등: 접수 여부 불명 → 재전송 금지
            state, no, body = "UNKNOWN", None, {"error": type(e).__name__}
        journal_add(dict(key=key, ticker=ticker, side=side, qty=qty, price=round(price, 2),
                         state=state, ord_no=no, reason=reason, msg=str(body)[:200], ny_day=ny_day,
                         order_type=order_type))
        if state == "ACKED" and side == "BUY":
            self.cash_left -= notional
        print(f"    [키움] {side} {ticker} {qty}주 {order_type.upper()} @{price:.2f} → {state} {no or ''}")
        return {"ok": state == "ACKED", "status": state, "ord_no": no}

    def _skip(self, key, ticker, side, qty, price, why):
        print(f"    [건너뜀] {ticker} {side} {qty}주 @{price:.2f}: {why}")
        if self.live:
            journal_add(dict(key=key, ticker=ticker, side=side, qty=qty, price=round(price, 2),
                             state="SKIPPED", reason=why))
        return {"ok": False, "status": "SKIPPED"}

"""
단계형(1→2→3) 매수/매도 상태머신.

매수 (구름 아래 상태에서 시작)
  B1. RSI가 31 초과였다가 30 이하로 하락          → 1주
  B2. (B1 이후) MACD 골든크로스                   → 2주
  B3. (B2 이후) 종가가 구름 상단을 상향 돌파한 뒤
      다시 하락하되 구름 하단은 이탈하지 않음       → 6주

매도 (보유 종목 한정, 구름 위 상태에서 시작)
  S1. MACD 데드크로스                            → 1주
  S2. (S1 이후) RSI 55 이하로 하락                → 2주
  S3. (S2 이후) 종가가 전환선 아래로 이탈          → 잔량 전부

안전장치 (항상 우선)
  STOP. 종가가 평균단가 대비 -25% 이하            → 전량 손절
  BRK.  B3까지 보유 중 S1/S2 없이,
        전환선 위로 반등했다가 다시 전환선 아래로 / 또는 구름 하단 이탈 → 전량 매도

신호는 일봉 '종가' 기준으로 판정하고, 주문은 '다음 거래일 시가'에 체결한다고 가정.
"""
from dataclasses import dataclass, field, asdict
import math


@dataclass
class StrategyConfig:
    # 지표 파라미터
    rsi_period: int = 14
    rsi_arm: float = 31.0          # 이 값 '초과'였던 적이 있어야
    rsi_buy: float = 30.0          # 이 값 '이하'로 떨어지면 B1
    rsi_sell: float = 55.0         # S2 기준
    # B1 RSI 판정 (2026-11-27 추가, 기본값 = 기존 규칙 그대로)
    #  "cross_down": RSI 31 초과였다가 30 이하로 하락 (기존)
    #  "cross_up"  : 전일 RSI 30 이하 → 당일 30 초과 (과매도에서 반등 확인)
    b1_rsi_mode: str = "cross_down"
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    tenkan: int = 9
    kijun: int = 26
    senkou_b: int = 52
    displacement: int = 26

    # 수량
    buy_qty: tuple = (1, 2, 6)        # 2026-11-21 변경 (이전 5/10/30, 그 전 10/20/60) — 자금 늘면 다시 키울 것
    sell_qty: tuple = (1, 2, 6)       # S1=1, S2=2. S3·손절·이탈전량은 수량과 관계없이 잔량 전부
    b1_max_price: float | None = 1000.0  # 2026-11-24: 판단가격이 주당 $1,000 넘는 종목은 신규 진입(B1) 안 함. B2·B3·매도는 그대로
    max_buy_usd: float | None = 3000.0  # 2026-11-21: 단계별 매수금액(수량×판단가격) 상한. 넘으면 $3,000 안의 최대 수량. 0주면 그 단계 매수 안 함(단계 유지)

    # 상태 조건 (문구 그대로: 매수 1·2는 구름 아래, 매도 1·2는 구름 위)
    buy1_require_below: bool = True
    buy2_require_below: bool = True
    sell1_require_above: bool = True
    sell2_require_above: bool = True

    # B3 '다시 하락' 정의
    #  "into_cloud": 돌파 후 종가가 다시 구름 상단 이하로 내려왔지만 하단 이상 (기본)
    #  "down_day"  : 돌파 후 종가가 전일보다 하락했지만 구름 하단 이상
    pullback_mode: str = "into_cloud"

    # B1 다음 B2(구름 아래 골든크로스) 없이 구름 돌파 후 눌림이 오면 B2 를 건너뛰고 바로 B3 (기본 끔 = 실매매 영향 없음)
    b3_from_b1: bool = False

    # B2.5 (2026-11-28 추가, 기본 끔 = 실매매 영향 없음): B2 이후 종가가 구름 상단을 처음 돌파한 날 b25_qty 주 매수
    #  (단계는 2 그대로, 진입 1회당 1번. 이후 B3 눌림 매수는 기존대로)
    b25_qty: int = 0
    brk_from_b25: bool = False
    # 2026-11-30 ATR·EMA 청산 시나리오 (기본 "stage" = 기존 S1~S3·손절·BRK, 실매매 영향 없음)
    #  "atr_ema": 매수(B1/B2/B3)할 때마다 손절가 = 그 매수가 - atr_mult x N(ATR) 로 갱신(보유 전체에 적용),
    #             종가가 EMA(ema_exit) 위로 한 번 올라간 뒤 다시 아래로 내려오면 전량 청산. S1~S3·-25%·BRK 는 쓰지 않음
    exit_mode: str = "stage"
    atr_period: int = 20
    atr_mult: float = 2.0
    ema_exit: int = 10   # True → BRK(이탈 전량매도)를 B3 뿐 아니라 B2.5 를 산 뒤부터 적용 (기본 끔)

    # S2 판정 방식
    #  "cross": 전일 RSI>55 → 당일 RSI<=55 (문구 '떨어졌을 때' 그대로, 기본)
    #  "level": S1 이후 RSI<=55 이면 즉시
    rsi_sell_mode: str = "cross"

    # S3(매도 3단계) 기준선: "cloud_bot"(구름 하단, 기본) | "cloud_top"(구름 상단) | "kijun"(기준선) | "tenkan"(전환선)
    s3_line: str = "tenkan"                 # 2026-11-15 D안 채택 (이전: cloud_bot)
    s3_trail_pct: float | None = None       # 예: 0.08 → S2 이후 최고 종가 대비 -8% 하락 시 S3 (s3_line 대신)

    # BRK(B3 보유분 이탈 전량매도) 기준선: "cloud_bot"(기본) | "cloud_top" | "kijun" | "tenkan"
    #  cloud_bot 이외: B3 이후 종가가 그 선 위로 한 번 올라간 뒤 다시 아래로 내려오면 전량 매도
    #  (구름 하단 이탈은 항상 함께 적용 = 최후 안전장치)
    brk_line: str = "tenkan"                # 2026-11-15 D안 채택 (이전: cloud_bot)

    # ── 안전장치 (기본 ON, 전략 규칙에 포함) ──
    stop_loss_pct: float | None = 0.25      # 평단 대비 -25% 이하 종가 → 전량 손절 (2026-11-15 변경, 이전 -15%)
    stop_loss_max_stage: int | None = None  # 예: 2 → 매수 2단계까지만 손절 적용(3단계 보유분은 BRK가 관리)
    breakdown_sells_all: bool = True        # B3까지 보유 중, S1/S2 전이라도 구름 하단 이탈 → 전량 매도

    # ── 단계별 손절 (2026-11-27 추가, 기본 끔 = NQ30 영향 없음 / NQ60 에서 켬) ──
    stop_b1_pct: float | None = None        # 예: 0.10 → 매수 1단계(B1)만 보유 중 종가 ≤ 평단 x 0.90 이면 전량 손절
    stop_b2_b1_low: bool = False            # True → 매수 2단계(B2)까지 보유 중 종가 ≤ B1 신호봉 저가 이면 전량 손절


@dataclass
class TickerState:
    shares: int = 0
    avg_cost: float = 0.0
    buy_stage: int = 0
    sell_stage: int = 0
    rsi_armed: bool = False
    breakout_seen: bool = False
    peak_after_s2: float = 0.0
    brk_armed: bool = False
    last_date: str | None = None
    b1_low: float = 0.0          # B1 신호봉 저가 (stop_b2_b1_low 용)
    b25_done: bool = False       # B2.5 매수 완료 여부
    stop_px: float = 0.0         # atr_ema 손절가
    ema_armed: bool = False      # atr_ema: 매수 후 종가가 EMA 위로 올라간 적 있음

    def reset_cycle(self):
        self.avg_cost = 0.0
        self.buy_stage = 0
        self.sell_stage = 0
        self.breakout_seen = False
        self.peak_after_s2 = 0.0
        self.brk_armed = False
        self.b1_low = 0.0
        self.b25_done = False
        self.stop_px = 0.0
        self.ema_armed = False

    to_dict = asdict

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


@dataclass
class Order:
    side: str          # "BUY" / "SELL"
    qty: int
    stage: str         # "B1".."B3", "S1".."S3", "STOP" 등
    reason: str
    ref_close: float = 0.0


def _nan(*xs):
    return any(x is None or (isinstance(x, float) and math.isnan(x)) for x in xs)


S3_NAMES = {"cloud_bot": "구름 하단 이탈", "cloud_top": "구름 상단 이탈",
            "kijun": "기준선 이탈", "tenkan": "전환선 이탈"}


def _s3_name(cfg):
    return f"S2 이후 고점 대비 -{cfg.s3_trail_pct:.0%}" if cfg.s3_trail_pct else S3_NAMES[cfg.s3_line]


def _s3_hit(st, cur, cfg):
    c = cur["Close"]
    if cfg.s3_trail_pct:
        st.peak_after_s2 = max(st.peak_after_s2, c)
        return c <= st.peak_after_s2 * (1 - cfg.s3_trail_pct)
    line = cur.get(cfg.s3_line)
    return line is not None and not (isinstance(line, float) and math.isnan(line)) and c < line


def _brk_hit(st, cur, cfg):
    c, bot = cur["Close"], cur["cloud_bot"]
    if c < bot:
        return True
    if cfg.brk_line == "cloud_bot":
        return False
    line = cur.get(cfg.brk_line)
    if line is None or (isinstance(line, float) and math.isnan(line)):
        return False
    if c > line:
        st.brk_armed = True                 # 반등 확인
        return False
    return st.brk_armed and c < line


def _brk_name(st, cur, cfg):
    if cur["Close"] < cur["cloud_bot"] or cfg.brk_line == "cloud_bot":
        return "구름 하단 이탈"
    return S3_NAMES[cfg.brk_line] + "(반등 후)"


def evaluate_bar(st: TickerState, cur: dict, prev: dict, cfg: StrategyConfig,
                 allow_entry: bool = True) -> list[Order]:
    """
    한 종목의 '확정된' 일봉 하나를 평가하고 다음 시가에 낼 주문을 돌려준다.
    cur/prev: Close, rsi, macd, macd_sig, cloud_top, cloud_bot 키를 가진 dict
    allow_entry: False면 신규 진입(B1)만 막는다. B2·B3·매도는 진행 중인 종목이면 항상 판정.
                 (매매 대상 = 그날 나스닥 시총 상위 30 → 1단계에만 적용)
    st는 단계(stage)가 즉시 갱신된다. 보유수량(shares)은 체결 시 apply_fill로 갱신.
    """
    c, top, bot = cur["Close"], cur["cloud_top"], cur["cloud_bot"]
    r, pr = cur["rsi"], prev["rsi"]
    m, s, pm, ps = cur["macd"], cur["macd_sig"], prev["macd"], prev["macd_sig"]
    if _nan(c, top, bot, r, pr, m, s, pm, ps):
        return []

    below = c < bot
    above = c > top

    # RSI 30 하향 '이벤트' (31 초과로 무장 → 30 이하에서 1회 발생)
    if r > cfg.rsi_arm:
        st.rsi_armed = True
    rsi_buy_event = False
    if cfg.b1_rsi_mode == "cross_up":
        rsi_buy_event = pr <= cfg.rsi_buy < r
    elif st.rsi_armed and r <= cfg.rsi_buy:
        rsi_buy_event = True
        st.rsi_armed = False

    golden = pm <= ps and m > s
    dead = pm >= ps and m < s
    if cfg.rsi_sell_mode == "level":
        rsi_sell_event = r <= cfg.rsi_sell
    else:
        rsi_sell_event = pr > cfg.rsi_sell and r <= cfg.rsi_sell

    orders: list[Order] = []

    # ───────── 매도 (보유 시) ─────────
    if st.shares > 0 and cfg.exit_mode == "atr_ema":
        e = cur.get("ema_exit")
        if st.stop_px > 0 and c <= st.stop_px:
            st.sell_stage = 3
            return [Order("SELL", st.shares, "STOP", f"손절가 {st.stop_px:,.2f} (매수가-{cfg.atr_mult:g}N)", c)]
        if e is not None and not _nan(e):
            if c > e:
                st.ema_armed = True
            elif st.ema_armed and c < e:
                st.sell_stage = 3
                return [Order("SELL", st.shares, "EMA", f"종가 < EMA{cfg.ema_exit} 청산", c)]
    elif st.shares > 0:
        stop_applies = cfg.stop_loss_max_stage is None or st.buy_stage <= cfg.stop_loss_max_stage
        if cfg.stop_loss_pct and stop_applies and st.avg_cost > 0 and c <= st.avg_cost * (1 - cfg.stop_loss_pct):
            st.sell_stage = 3
            return [Order("SELL", st.shares, "STOP", f"손절 {cfg.stop_loss_pct:.0%}", c)]
        if cfg.stop_b1_pct and st.buy_stage == 1 and st.avg_cost > 0 and c <= st.avg_cost * (1 - cfg.stop_b1_pct):
            st.sell_stage = 3
            return [Order("SELL", st.shares, "STOP", f"B1 손절 평단 -{cfg.stop_b1_pct:.0%}", c)]
        if cfg.stop_b2_b1_low and st.buy_stage == 2 and st.b1_low > 0 and c <= st.b1_low:
            st.sell_stage = 3
            return [Order("SELL", st.shares, "STOP", f"B2 손절 B1봉 저가 {st.b1_low:,.2f} 이하", c)]

        if st.sell_stage == 0 and dead and (above or not cfg.sell1_require_above):
            st.sell_stage = 1
            orders.append(Order("SELL", min(cfg.sell_qty[0], st.shares), "S1", "구름 위 MACD 데드크로스", c))
        elif st.sell_stage == 1 and rsi_sell_event and (above or not cfg.sell2_require_above):
            st.sell_stage = 2
            st.peak_after_s2 = c
            orders.append(Order("SELL", min(cfg.sell_qty[1], st.shares), "S2", f"RSI {r:.1f} ≤ {cfg.rsi_sell}", c))
        elif st.sell_stage == 2 and _s3_hit(st, cur, cfg):
            st.sell_stage = 3
            orders.append(Order("SELL", st.shares, "S3", _s3_name(cfg) + "(잔량 전부)", c))
        elif (cfg.breakdown_sells_all and st.sell_stage < 2
              and (st.buy_stage >= 3 or (cfg.brk_from_b25 and st.b25_done)) and _brk_hit(st, cur, cfg)):
            st.sell_stage = 3
            orders.append(Order("SELL", st.shares, "BRK", _brk_name(st, cur, cfg) + " 안전장치(전량)", c))

        if orders or st.sell_stage > 0:
            return orders  # 매도 사이클이 시작되면 추가 매수 중단

    # ───────── 매수 ─────────
    if st.buy_stage == 0:
        q = buy_qty_for(cfg, 0, c)
        price_ok = not cfg.b1_max_price or c <= cfg.b1_max_price
        if allow_entry and rsi_buy_event and (below or not cfg.buy1_require_below) and q > 0 and price_ok:
            st.buy_stage = 1
            lo = cur.get("Low")
            st.b1_low = float(lo) if lo is not None and not _nan(lo) else 0.0
            orders.append(Order("BUY", q, "B1", f"구름 아래 RSI {r:.1f} ≤ {cfg.rsi_buy}", c))
    elif st.buy_stage == 1:
        q = buy_qty_for(cfg, 1, c)
        if golden and (below or not cfg.buy2_require_below) and q > 0:
            st.buy_stage = 2
            st.breakout_seen = False
            st.b25_done = False
            orders.append(Order("BUY", q, "B2", "구름 아래 MACD 골든크로스", c))
        elif cfg.b3_from_b1:
            if not st.breakout_seen:
                if c > top:
                    st.breakout_seen = True      # B1 상태에서 구름 돌파 확인
            elif c < bot:
                st.breakout_seen = False
            else:
                pull = c < prev["Close"] if cfg.pullback_mode == "down_day" else c <= top
                q3 = buy_qty_for(cfg, 2, c)
                if pull and q3 > 0:
                    st.buy_stage = 3
                    orders.append(Order("BUY", q3, "B3", "B2 없이 구름 돌파 후 눌림(B2 건너뜀)", c))
    elif st.buy_stage == 2:
        if not st.breakout_seen:
            if c > top:
                st.breakout_seen = True          # 구름 상향 돌파 확인 → 다음 봉부터 눌림 대기
                if cfg.b25_qty and not st.b25_done:
                    q25 = int(cfg.b25_qty)
                    if cfg.max_buy_usd and c > 0:
                        q25 = min(q25, int(cfg.max_buy_usd // c))
                    if q25 > 0:
                        st.b25_done = True
                        orders.append(Order("BUY", q25, "B2.5", "B2 이후 구름 상단 돌파", c))
        else:
            if c < bot:
                st.breakout_seen = False         # 하단까지 이탈 = 돌파 실패, 재돌파 대기
            else:
                if cfg.pullback_mode == "down_day":
                    pull = c < prev["Close"]
                else:
                    pull = c <= top
                q = buy_qty_for(cfg, 2, c)
                if pull and q > 0:
                    st.buy_stage = 3
                    orders.append(Order("BUY", q, "B3", "구름 돌파 후 눌림(하단 미이탈)", c))
    _set_atr_stop(st, cur, cfg, orders)
    return orders


def _set_atr_stop(st, cur, cfg, orders):
    if cfg.exit_mode == "atr_ema" and any(o.side == "BUY" for o in orders):
        n = cur.get("atr")
        if n is not None and not _nan(n):
            st.stop_px = float(cur["Close"]) - cfg.atr_mult * float(n)


def buy_qty_for(cfg: "StrategyConfig", idx: int, price: float) -> int:
    """단계 매수 수량 = min(단계 수량, floor(max_buy_usd / 가격))."""
    q = int(cfg.buy_qty[idx])
    if cfg.max_buy_usd and price > 0:
        q = min(q, int(cfg.max_buy_usd // price))
    return max(q, 0)


def apply_fill(st: TickerState, side: str, qty: int, price: float):
    """체결 반영. 매도 후 잔량 0이면 사이클 초기화."""
    if qty <= 0:
        return
    if side == "BUY":
        total = st.avg_cost * st.shares + price * qty
        st.shares += qty
        st.avg_cost = total / st.shares
    else:
        st.shares -= min(qty, st.shares)
        if st.shares == 0:
            st.reset_cycle()

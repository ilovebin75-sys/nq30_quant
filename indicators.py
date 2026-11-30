"""기술적 지표: RSI(Wilder), MACD(12,26,9), 일목균형표(9,26,52)"""
import numpy as np
import pandas as pd


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.fillna(100.0).where(avg_gain.notna())


def macd(close: pd.Series, fast=12, slow=26, signal=9):
    ema_f = close.ewm(span=fast, adjust=False).mean()
    ema_s = close.ewm(span=slow, adjust=False).mean()
    line = ema_f - ema_s
    sig = line.ewm(span=signal, adjust=False).mean()
    return line, sig


def ichimoku(high, low, tenkan=9, kijun=26, senkou_b=52, displacement=26):
    """현재 봉 위치의 구름(선행스팬 A/B는 26봉 앞으로 이동된 값)을 반환"""
    t = (high.rolling(tenkan).max() + low.rolling(tenkan).min()) / 2
    k = (high.rolling(kijun).max() + low.rolling(kijun).min()) / 2
    span_a = ((t + k) / 2).shift(displacement)
    span_b = ((high.rolling(senkou_b).max() + low.rolling(senkou_b).min()) / 2).shift(displacement)
    top = np.maximum(span_a, span_b)
    bot = np.minimum(span_a, span_b)
    return t, k, span_a, span_b, top, bot


def add_indicators(df: pd.DataFrame, cfg) -> pd.DataFrame:
    """df: Open/High/Low/Close 컬럼을 가진 일봉"""
    out = df.copy()
    out["rsi"] = rsi(out["Close"], cfg.rsi_period)
    out["macd"], out["macd_sig"] = macd(out["Close"], cfg.macd_fast, cfg.macd_slow, cfg.macd_signal)
    (out["tenkan"], out["kijun"], out["span_a"], out["span_b"],
     out["cloud_top"], out["cloud_bot"]) = ichimoku(
        out["High"], out["Low"], cfg.tenkan, cfg.kijun, cfg.senkou_b, cfg.displacement)
    # 2026-11-30: ATR(N) · EMA10 (exit_mode="atr_ema" 시나리오용, 다른 규칙에는 영향 없음)
    pc = out["Close"].shift(1)
    tr = pd.concat([out["High"] - out["Low"], (out["High"] - pc).abs(), (out["Low"] - pc).abs()], axis=1).max(axis=1)
    p_ = int(getattr(cfg, "atr_period", 20))
    out["atr"] = tr.ewm(alpha=1 / p_, adjust=False, min_periods=p_).mean()
    out["ema_exit"] = out["Close"].ewm(span=int(getattr(cfg, "ema_exit", 10)), adjust=False).mean()
    return out

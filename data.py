"""yfinance 일봉 다운로드 (수정주가)."""
import pandas as pd


def download(tickers: list[str], start=None, period=None) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    kw = dict(interval="1d", auto_adjust=True, group_by="ticker", progress=False, threads=True)
    raw = yf.download(tickers, start=start, **kw) if start else yf.download(tickers, period=period or "2y", **kw)
    out = {}
    for t in tickers:
        try:
            df = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
            df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
            if len(df) > 80:
                df.index = pd.to_datetime(df.index).tz_localize(None)
                out[t] = df
        except KeyError:
            pass
    missing = set(tickers) - set(out)
    if missing:
        print(f"[data] 데이터 없음/부족: {sorted(missing)}")
    return out

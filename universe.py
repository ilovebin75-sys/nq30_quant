"""나스닥100 구성종목: 위키백과에서 최신 목록을 받고, 실패하면 내장 목록 사용."""
import io

# 다른 프로그램에서 운용 중인 종목 — 이 프로그램은 절대 매매하지 않음
EXCLUDE = {"QQQM", "QLD", "TQQQ", "TSLL", "NVDA", "SPCX", "SCHD", "ANT"}   # NVDA·SPCX: 계좌에 따로 보유, SCHD: 사용자 요청(2026-11-15), ANT: 사용자 요청(2026-11-28)


def apply_exclude(tickers, extra=None):
    ex = EXCLUDE | {t.upper() for t in (extra or [])}
    kept = [t for t in tickers if t.upper() not in ex]
    removed = sorted(set(tickers) - set(kept))
    print(f"[universe] 제외 목록: {sorted(ex)}" + (f" → 이번 대상에서 뺀 종목: {removed}" if removed else ""))
    return kept


# 현재 나스닥100 구성종목 (시가총액 순, 2026-11 기준 / GOOG는 GOOGL과 같은 회사라 제외)
# ※ 매년 12월 정기변경 때 갱신 필요
CURRENT_BY_CAP = """
AAPL NVDA MSFT GOOGL AMZN SPCX AVGO META TSLA WMT MU AMD ASML COST PLTR CSCO INTC AMAT
LRCX TXN PANW NFLX AMGN LIN CRWD GILD ARM KLAC PEP ADI SHOP QCOM TMUS ISRG MRVL VRTX APP
SNDK ADP SBUX STX BKNG PDD WDC ABNB MAR CEG REGN CSX ADBE FTNT INTU MNST MRNA CTAS CMCSA
CDNS SNPS MDLZ MELI DASH ROST ORLY HON AEP MPWR NXPI DDOG FAST PCAR IDXX ADSK LITE XEL HONA
CCEP FANG KDP PYPL BKR EXC ROP TRI WDAY MSTR FER TTWO PAYX TER RKLB ALAB GEHC ODFL NBIS
MCHP DXCM CRWV CPRT AXON ALNY
""".split()
FALLBACK = CURRENT_BY_CAP

# ★ 이 전략의 기본 매매 대상: 나스닥 시가총액 상위 30
TOP_N = 30


def daily_top(n: int = TOP_N, cache="universe_today.json", exclude=None) -> list[str]:
    """
    매일 야후 시가총액으로 나스닥100 상위 n을 다시 뽑는다.
    실패하면 마지막으로 저장한 목록 → 그것도 없으면 내장 순위.
    결과와 편입/이탈 종목을 universe_today.json / universe_log.csv에 기록.
    """
    import json, os, datetime as dt
    prev = None
    if os.path.exists(cache):
        prev = json.load(open(cache, encoding="utf-8"))
    ex = EXCLUDE | {t.upper() for t in (exclude or [])}
    cands = [t for t in dict.fromkeys(nasdaq100() + CURRENT_BY_CAP) if t.upper() not in ex and t != "GOOG"]
    try:
        import yfinance as yf
        caps = {}
        for t in cands:
            try:
                caps[t] = float(yf.Ticker(t).fast_info["market_cap"] or 0)
            except Exception:
                caps[t] = 0.0
        if sum(v > 0 for v in caps.values()) < n:
            raise RuntimeError("시가총액 조회 결과 부족")
        top = sorted(caps, key=caps.get, reverse=True)[:n]
        src = "야후 시가총액"
    except Exception as e:
        if prev:
            print(f"[universe] 순위 조회 실패 → {prev['date']} 목록 사용 ({e})")
            return prev["top"]
        print(f"[universe] 순위 조회 실패 → 내장 순위 사용 ({e})")
        return [t for t in CURRENT_BY_CAP if t.upper() not in ex][:n]

    today = dt.date.today().isoformat()
    if prev:
        new_in = [t for t in top if t not in prev["top"]]
        out = [t for t in prev["top"] if t not in top]
        if new_in or out:
            print(f"[universe] 신규 편입: {new_in or '-'} / 이탈: {out or '-'}")
            new = not os.path.exists("universe_log.csv")
            with open("universe_log.csv", "a", encoding="utf-8-sig") as f:
                if new:
                    f.write("date,in,out\n")
                f.write(f"{today},{' '.join(new_in)},{' '.join(out)}\n")
    json.dump({"date": today, "top": top, "caps": {t: caps[t] for t in top}},
              open(cache, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[universe] 오늘의 상위 {n} ({src}): {', '.join(top)}")
    return top


def nasdaq_top(n: int = TOP_N, refresh: bool = False) -> list[str]:
    """시가총액 상위 n개. refresh=True면 yfinance로 시가총액을 다시 조회해 순위 갱신."""
    base = list(CURRENT_BY_CAP)
    if refresh:
        try:
            import yfinance as yf
            caps = {}
            for t in base:
                try:
                    caps[t] = yf.Ticker(t).fast_info["market_cap"] or 0
                except Exception:
                    caps[t] = 0
            base = sorted(base, key=lambda t: caps[t], reverse=True)
            print("[universe] 시가총액 순위 갱신 완료")
        except Exception as e:
            print(f"[universe] 순위 갱신 실패 → 내장 순위 사용 ({e})")
    top = [t for t in base if t.upper() not in EXCLUDE][:n]
    print(f"[universe] 나스닥 상위 {n} (제외 종목 뺀 뒤): {', '.join(top)}")
    return top


def nasdaq100() -> list[str]:
    try:
        import pandas as pd
        import requests
        html = requests.get(
            "https://en.wikipedia.org/wiki/Nasdaq-100",
            headers={"User-Agent": "Mozilla/5.0"}, timeout=15).text
        for t in pd.read_html(io.StringIO(html)):
            for col in ("Ticker", "Symbol"):
                if col in t.columns and 90 <= len(t) <= 110:
                    return [str(x).strip().replace(".", "-") for x in t[col]]
    except Exception as e:
        print(f"[universe] 위키 목록 실패 → 내장 목록 사용 ({e})")
    return list(dict.fromkeys(FALLBACK))

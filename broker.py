"""
주문 실행기
  PaperBroker : 실제 주문 없이 orders_log.csv에 기록 (기본)
  KISBroker   : 한국투자증권 Open API 해외주식(미국) 지정가 주문
                ※ 반드시 모의투자(mock=True)로 먼저 검증하세요.
                ※ tr_id·필드는 KIS 공식 문서(apiportal.koreainvestment.com)와 대조 후 사용.
"""
import csv
import datetime as dt
import json
import os
import time


class PaperBroker:
    def __init__(self, log_path="orders_log.csv"):
        self.log_path = log_path

    def place(self, ticker, side, qty, limit_price, tag=""):
        new = not os.path.exists(self.log_path)
        with open(self.log_path, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "ticker", "side", "qty", "limit", "tag", "result"])
            w.writerow([dt.datetime.now().isoformat(timespec="seconds"), ticker, side, qty,
                        round(limit_price, 2), tag, "PAPER"])
        return {"ok": True, "paper": True}


class KISBroker:
    REAL = "https://openapi.koreainvestment.com:9443"
    MOCK = "https://openapivts.koreainvestment.com:29443"
    TR = {  # (실전, 모의)
        "BUY": ("TTTT1002U", "VTTT1002U"),
        "SELL": ("TTTT1006U", "VTTT1001U"),
    }

    def __init__(self, app_key, app_secret, account, product="01", mock=True,
                 token_cache=".kis_token.json"):
        import requests
        self.rq = requests
        self.key, self.secret = app_key, app_secret
        self.cano, self.prod = account, product
        self.mock = mock
        self.base = self.MOCK if mock else self.REAL
        self.token_cache = token_cache
        self.token = self._token()

    def _token(self):
        if os.path.exists(self.token_cache):
            c = json.load(open(self.token_cache))
            if c.get("base") == self.base and c["exp"] > time.time() + 600:
                return c["token"]
        r = self.rq.post(f"{self.base}/oauth2/tokenP", json={
            "grant_type": "client_credentials", "appkey": self.key, "appsecret": self.secret}, timeout=10)
        r.raise_for_status()
        j = r.json()
        json.dump({"token": j["access_token"], "exp": time.time() + int(j.get("expires_in", 86400)),
                   "base": self.base}, open(self.token_cache, "w"))
        return j["access_token"]

    def place(self, ticker, side, qty, limit_price, tag=""):
        tr_id = self.TR[side][1 if self.mock else 0]
        body = {
            "CANO": self.cano, "ACNT_PRDT_CD": self.prod,
            "OVRS_EXCG_CD": "NASD", "PDNO": ticker,
            "ORD_QTY": str(int(qty)), "OVRS_ORD_UNPR": f"{limit_price:.2f}",
            "ORD_SVR_DVSN_CD": "0", "ORD_DVSN": "00",   # 00 = 지정가
        }
        if side == "SELL":
            body["SLL_TYPE"] = "00"
        headers = {"content-type": "application/json; charset=utf-8",
                   "authorization": f"Bearer {self.token}",
                   "appkey": self.key, "appsecret": self.secret, "tr_id": tr_id, "custtype": "P"}
        r = self.rq.post(f"{self.base}/uapi/overseas-stock/v1/trading/order",
                         headers=headers, json=body, timeout=10)
        j = r.json()
        ok = j.get("rt_cd") == "0"
        print(f"[KIS] {side} {ticker} {qty}주 @{limit_price:.2f} → {'OK' if ok else 'FAIL'} {j.get('msg1', '')}")
        time.sleep(0.25)  # 초당 호출 제한
        return {"ok": ok, "raw": j}

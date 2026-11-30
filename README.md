# 나스닥 상위 30 단계형 퀀트 자동매매 (RSI · MACD · 일목균형표)

**매매 대상: 그날의 나스닥100 시가총액 상위 30종목 — 1단계(신규 진입)에만 적용**
- `live.py`는 매일 야후 시가총액으로 상위 30을 다시 뽑아 `universe_today.json`에 저장. 편입/이탈은 `universe_log.csv`에 기록
- 1단계 매수: 그날 상위 30 종목만
- 2·3단계 매수와 매도·손절: 1단계를 산 종목이면 순위와 관계없이 계속 진행
- 조회 실패 시 전날 목록 → 그것도 없으면 내장 순위(`CURRENT_BY_CAP`, 2026-11) 사용
- 매일 갱신 대신 내장 순위로 고정: `--static-top` / 다른 개수: `--top 50`
- 백테스트는 과거 날짜별 순위 데이터가 없어 내장 순위(현재 기준) 고정 목록으로 실행

## 전략 규칙 (코드 기준)
신호는 **일봉 종가**로 판정 → **다음 거래일 시가**에 주문. 단계는 반드시 1→2→3 순서로만 진행.

| 구분 | 단계 | 조건 | 수량 |
|---|---|---|---|
| 매수 | B1 | 종가 < 구름 하단 상태에서 RSI(14)가 31 초과였다가 30 이하로 하락 | 1주 |
| 매수 | B2 | B1 이후, 종가 < 구름 하단 상태에서 MACD(12,26,9) 골든크로스 | 2주 |
| 매수 | B3 | B2 이후, 종가가 구름 상단 위로 돌파 → 이후 종가가 다시 구름 상단 이하로 내려왔지만 구름 하단 이상 | 6주 |
| 매도 | S1 | 보유 중 + 종가 > 구름 상단 상태에서 MACD 데드크로스 | 1주 |
| 매도 | S2 | S1 이후, 종가 > 구름 상단 상태에서 RSI가 55 초과 → 55 이하 | 2주 |
| 매도 | S3 | S2 이후, 종가 < 전환선 (2026-11-15 변경, 이전: 구름 하단) | 잔량 전부 |
| 안전장치 | STOP | 보유 중 종가가 평균단가 대비 -25% 이하 (단계 무관, 최우선, 2026-11-15 변경) | 전량 |
| 안전장치 | BRK | B3까지 보유 중, S1/S2 없이 ① 전환선 위로 반등 후 다시 전환선 아래 또는 ② 종가 < 구름 하단 (2026-11-15 변경) | 전량 |

- 구름 = 현재 봉 위치의 선행스팬1·2 (9/26/52, 26봉 선행). "하단선" = 두 스팬 중 낮은 값.
- 매도 사이클이 시작되면 그 종목의 추가 매수는 중단. 잔량이 0이 되면 단계 초기화 후 다시 B1부터.
- 보유 수량보다 큰 매도는 보유분까지만 (예: B1·B2만 해서 30주면 S1 10주 → S2 20주로 종료).
- B3 대기 중 종가가 구름 하단까지 이탈하면 "돌파 실패"로 보고 재돌파를 기다림.

## 옵션 (`strategy.py`의 `StrategyConfig`)
수량: `buy_qty=(5, 10, 30)`, `sell_qty=(5, 10, 30)` (2026-11-16 변경, 이전 10/20/60)

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `pullback_mode` | `into_cloud` | B3 눌림 정의. `down_day` = 돌파 후 전일 대비 하락 + 하단 미이탈 |
| `rsi_sell_mode` | `cross` | S2. `level` = S1 이후 RSI≤55면 즉시 |
| `buy1/2_require_below`, `sell1/2_require_above` | True | 구름 위치 조건 적용 여부 |
| `stop_loss_pct` | 0.25 | 평단 대비 손절 비율 (None이면 끔) |
| `breakdown_sells_all` | True | B3까지 보유 중일 때 S1/S2 전이라도 이탈 시 전량 매도 |
| `s3_line` | `tenkan` | S3 기준선: tenkan / kijun / cloud_top / cloud_bot |
| `brk_line` | `tenkan` | BRK 기준선(반등 후 이탈), 구름 하단 이탈은 항상 함께 적용 |
| `stop_loss_max_stage` | None | 2로 두면 매수 2단계까지만 손절 적용 |

안전장치를 두는 이유: 손절이 없으면 B1(구름 아래)에서 산 뒤 계속 하락할 때 출구가 없고,
이탈 전량매도가 없으면 데드크로스 없이 급락할 때 S3가 발동하지 않습니다.
BRK를 B3 보유 이후로 한정한 것은 B1·B2가 원래 구름 아래에서 사는 단계라, 매수 직후 바로 팔리지 않게 하려는 것입니다.
안전장치 없이 비교하려면 `--stop-loss 0 --no-breakdown-all`.

## 비교 테스트 스크립트
- `python3 yearly_report.py` 연도별 성과 + 단계별 매수·매도 회수/금액
- `python3 compare_topn.py` 시총 상위 N 비교
- `python3 compare_s3.py` 매도3 기준 비교
- `python3 compare_exit.py` 매도3 x 이탈 전량매도 조합 비교 (D안 채택 근거)
- `python3 compare_stop.py` 손절 규칙 비교

## 설치
```bash
pip install pandas numpy yfinance requests lxml
```

## 1) 백테스트
```bash
python backtest.py --start 2021-01-01 --capital 1000000
python backtest.py --start 2021-01-01 --stop-loss 0.10            # 손절 10%로 변경
python backtest.py --start 2021-01-01 --stop-loss 0 --no-breakdown-all   # 안전장치 끔
python backtest.py --tickers NVDA TSLA AMD --pullback down_day
```
결과: `out/trades.csv`(전 거래), `out/equity.csv`(일별 자산), `out/by_ticker.csv`(종목별 손익)
수수료 0.25%, 슬리피지 0.05% 가정. 현금 부족 시 살 수 있는 만큼만 체결.

## 2) 자동매매 (매일 1회)
```bash
python live.py --dry-run          # 오늘 낼 주문만 확인
python live.py                    # 페이퍼 트레이딩(orders_log.csv 기록 + state.json 저장)
python live.py --broker kis       # 한국투자증권 모의투자
python live.py --broker kis --real
```
KIS 환경변수: `KIS_APP_KEY`, `KIS_APP_SECRET`, `KIS_ACCOUNT`(계좌 앞 8자리), `KIS_PRODUCT`(01)

**실행 시각**: 미국장 개장 직후 — 겨울 KST 23:35, 서머타임 KST 22:35.
전일 확정 봉으로 판정하고, 전일 종가 ±1% 지정가로 주문합니다(`--buffer`로 조정).

예약 실행
- Windows 작업 스케줄러: 매일 23:35, `python C:\경로\nasdaq_quant\live.py --broker kis`
- macOS/Linux cron: `35 23 * * 1-5 cd ~/nasdaq_quant && python3 live.py --broker kis >> live.log 2>&1`

## 제외 종목 (다른 프로그램과 분리)
`universe.py`의 `EXCLUDE = {"QQQM", "QLD", "TQQQ", "TSLL", "NVDA", "SPCX", "SCHD"}` 종목은 백테스트·자동매매 모두에서 빠집니다.
`--tickers`로 직접 넣어도 빠집니다. 종목을 더 빼려면 `EXCLUDE`를 고치거나 `--exclude AAPL MSFT`처럼 붙이면 됩니다.

## 실전 전 체크리스트
1. KIS 해외주식 주문 API의 tr_id·필드를 공식 문서와 대조하고 **모의투자로 최소 2~3주** 운용.
2. `live.py`는 주문 성공 = 체결로 간주합니다. 지정가 미체결 시 `state.json`과 실제 잔고가 달라질 수 있으니 주기적으로 증권사 잔고와 맞춰 주세요(필요하면 `state.json`의 `shares` 직접 수정).
3. 60주 고정 수량은 고가주(예: 수백 달러 종목)에서 한 종목 수만 달러가 됩니다. 동시 진입 종목 수 × 90주 × 주가를 감당할 자금인지 확인.
4. 백테스트에서 쓴 옵션을 `live.py`의 `StrategyConfig()`에도 똑같이 넣을 것.
5. `python test_strategy.py`로 단계 순서 규칙 검증 가능.

투자 판단과 결과의 책임은 본인에게 있으며, 이 코드는 투자 권유가 아닙니다.

## 키움 실주문 연결 (`kiwoom_broker.py`)
기존 QQQM 자동매매(`~/stock_quant/qt`)와 같은 방식으로 `kiwoomcli`를 호출합니다. 기존 프로그램 파일은 건드리지 않습니다.

1. **미리보기** (주문 안 나감, 잔고·현금 조회 + 키움 주문 미리보기)
   `python3 live.py --broker kiwoom`
2. **실주문 허용 토큰** (오늘~최대 31일, 기존 QQQM과 같은 형식, 파일은 별도)
   `echo I_ACCEPT_REAL_ORDERS_UNTIL_$(TZ=America/New_York date -v+7d +%Y%m%d) > nq30_arm.txt`
3. **실주문** `python3 live.py --broker kiwoom --live`

안전장치
- 긴급 정지: `~/stock_quant/STOP` 또는 이 폴더의 `STOP` 파일 → 전체 정지 (기존 QQQM과 STOP 공유)
- 매도 실주문은 `kiwoom_config.json`의 `sell_cli_verified`를 `true`로 바꿔야 나감 (기본 false → 미리보기만)
- 주문당 한도 `max_order_notional_usd`(기본 $30,000), 주문가능 USD 합산 검사
- 저널 `kiwoom_journal.jsonl`: 같은 (봉 날짜·종목·단계) 재전송 금지, 접수 불명(UNKNOWN) 종목은 정지
- 매 실행 시작 시 키움 잔고 ↔ `state.json` 대조. 전날 낸 주문은 키움 잔고로 체결 반영, 주문 없이 수량이 다르면 그 종목 정지
- 접수되지 않은 주문(한도·현금 부족, 거절)은 단계도 되돌림 → 다음 신호를 다시 기다림

키움 앱에서 직접 매매했을 때
- 직접 **매도**(키움 수량 < 장부, 이 프로그램 미체결 주문 없음): 자동으로 장부를 키움 수량에 맞춤. 0주면 단계 초기화 → 다음 1단계 신호부터 다시 시작. 아침 리포트에 ℹ 로 표시
- 직접 **매수**(키움 수량 > 장부): 의도가 불분명해 그 종목만 정지 + 아침 리포트 ⚠ → 확인 후 state.json 수정 필요

주의
- 주문가능 현금은 QQQM 프로그램과 함께 씁니다

## 실행 방식 (2026-11-20 변경: 종가 LOC)
- `exec_mode = "loc_close"` (kiwoom_config.json): 뉴욕 **15:35** 장 마감 직전 현재가로 신호 판정 → **매수는 종가 LOC**(상한 = 현재가 +5%, `loc_limit_pct`), 매도는 지정가(현재가 -1%, `sell_buffer`)
- 한국시간 새벽 **05:35** (서머타임 04:35) 실행. 조기폐장일 등 장이 닫혀 있으면 자동으로 건너뜀
- 이전 방식(다음날 09:35 지정가)으로 돌리려면 `"exec_mode": "next_open"` + launchd 시각을 22:35/23:35로
- 아침 07:10 리포트 = 새벽 주문 결과(접수/거절/건너뜀) + 자금 + 진행 중 종목

## 매일 자동 실행 (macOS launchd)
설치·등록: `bash ~/Downloads/nasdaq_quant/setup_launchd.sh`
- 프로그램을 `~/nq30_quant`로 복사 (다운로드 폴더는 맥 보안상 자동 실행이 막힐 수 있음). 이후 이 폴더를 사용
- 한국시간 월~금 22:35 / 23:35 실행. 뉴욕 09:31~10:30·미국장 거래일일 때만 실제 동작
- `nq30_arm.txt`(허용 토큰)가 유효하면 실주문, 없거나 만료면 미리보기만
- 기록: `~/nq30_quant/live.log` (`tail -50 ~/nq30_quant/live.log`)
- 해제: `bash ~/nq30_quant/stop_launchd.sh` / 긴급 정지: `touch ~/stock_quant/STOP`
- 맥이 그 시각에 잠자기 상태면 실행되지 않음 → 전원 연결 + 잠자기 방지 권장

아침 리포트 (`morning_report.py`, 한국시간 화~토 07:10 자동 발송)
- 어제(뉴욕) 종가로 확정된 오늘 밤 매수·매도 예정, 매수 합계 vs 주문가능 USD → 부족하면 입금 필요액
- 진행 중 종목과 다음 매수 단계까지 가면 필요한 금액
- 메일·텔레그램은 QQQM 프로그램 설정(`~/stock_quant/qt_mail.json`, `qt_telegram.json`)을 그대로 사용
- 실주문 시작(허용 토큰 유효) 후에만 자동 발송. 그 전에는 morning.log 에만 기록
- 수동: `python3 morning_report.py` (화면만) / `python3 morning_report.py --send --force` (테스트 발송)

실주문 시작:
`echo I_ACCEPT_REAL_ORDERS_UNTIL_$(TZ=America/New_York date -v+7d +%Y%m%d) > ~/nq30_quant/nq30_arm.txt`
(최대 31일, 만료되면 자동으로 미리보기 모드로 돌아감)

# nq30_quant 작업 규칙

나스닥 종목을 키움 REST API(kiwoomcli)로 **실매매**하는 개인 퀀트 프로그램입니다.
작은 실수도 실제 주문·손실로 이어질 수 있으니 아래 규칙을 반드시 지킵니다.

## 1. 언어
- 모든 답변, 커밋 메시지, 코드 주석 설명은 **한국어**로 작성합니다.

## 2. 브랜치
- **`main` = 실매매용.** 직접 커밋·푸시·force-push 하지 않습니다.
- 모든 작업은 **`dev` 브랜치**에서 하고 `dev`에 푸시합니다.
- `main`에 합치는 것(merge)은 사용자가 **명시적으로 요청할 때만** 합니다.
- 작업 시작 전 `dev`가 `main`보다 뒤처져 있으면 먼저 사용자에게 알리고 맞춥니다.

## 3. 건드리지 않는 파일 (읽기·생성·수정·삭제 금지)
- **실주문 허용 스위치:** `nq30_arm.txt`, `*arm*.txt`, `STOP*` 파일
- **비밀값:** `.env`, `.kis_token.json` 등 토큰·키 파일
- **실매매 상태/기록:** `state.json`, `kiwoom_journal.jsonl`, `*.log`, `universe_log.csv`, `out/`
- 위 파일들은 `.gitignore`로 저장소에서 제외되어 있으며, `.gitignore`의 이 항목들을 지우지 않습니다.
- API 키·계좌번호·비밀번호를 코드에 하드코딩하지 않습니다.

## 4. 실매매에 영향을 주는 변경은 먼저 알리기
다음을 바꿀 때는 수정 전에 무엇이 어떻게 바뀌는지 사용자에게 설명합니다.
- 실매매 설정: `kiwoom_config.json` (주문 한도 `max_order_notional_usd`, `reserve_usd`, `exec_mode` 등)
- 주문 코드: `kiwoom_broker.py`, `broker.py`, `live.py`
- 매매 규칙: `strategy.py`, `universe.py`, `indicators.py`

## 5. 실행 금지
- 실제 주문을 내거나 키움 API를 호출하는 명령(`kiwoomcli`, `live.py`, `run_live.sh`)은 실행하지 않습니다.
  클라우드 환경은 키움에 IP 등록이 안 되어 있으며, 실주문은 노트북/서버에서만 합니다.
- launchd/cron 등록·해제 스크립트(`setup_launchd*.sh`, `stop_*.sh`)를 실행하지 않습니다.

## 6. 수정 후 테스트 (필수)
코드를 수정했으면 커밋 전에 저장소 루트에서 테스트를 실행하고 결과를 보고합니다.

```bash
python test_strategy.py      # 합성 데이터로 단계 순서·수량 규칙 검증 (네트워크 불필요)
```
- 실패하면 커밋하지 않고 원인과 함께 보고합니다.
- 매매 규칙을 바꾸면 `test_strategy.py`에 해당 규칙 검증도 추가합니다.
- 백테스트(`backtest.py`, `compare_*.py`)는 시세 다운로드가 필요할 수 있어, 네트워크가 막히면 그 사실을 보고합니다.

## 7. 구조 참고
- `live.py` : 실매매 진입점 / `strategy.py` : 매매 규칙 / `kiwoom_broker.py` : 키움 주문
- `backtest.py`, `compare_*.py` : 백테스트·비교 / `morning_report.py`, `yearly_report.py` : 리포트
- `README.md` : 운영 문서
- 실행 환경: Python 3.15, 의존성 `requirements.txt`

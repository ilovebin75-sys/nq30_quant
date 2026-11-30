#!/bin/bash
# 나스닥30 자동매매: ~/nq30_quant 에 설치 + 매일 자동 실행 등록 (macOS launchd)
#   실행: bash setup_launchd.sh
#   해제: bash ~/nq30_quant/stop_launchd.sh
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/nq30_quant"
LABEL="com.nq30.runner"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

PY="$(command -v python3)"
[ -z "$PY" ] && { echo "python3 를 찾을 수 없습니다"; exit 1; }
"$PY" -c "import pandas, yfinance" || { echo "python3 에 pandas/yfinance 가 없습니다: pip3 install -r requirements.txt"; exit 1; }
KW="$(command -v kiwoomcli || true)"
[ -z "$KW" ] && [ -x "$HOME/.local/bin/kiwoomcli" ] && KW="$HOME/.local/bin/kiwoomcli"
[ -z "$KW" ] && { echo "kiwoomcli 를 찾을 수 없습니다 (기존 QQQM 프로그램이 쓰는 키움 CLI)"; exit 1; }

# 1) 코드 복사 (실행 중 기록 파일은 덮어쓰지 않음)
mkdir -p "$DEST"
if [ "$SRC" != "$DEST" ]; then
  cp "$SRC"/*.py "$SRC"/README.md "$SRC"/requirements.txt "$SRC"/setup_launchd.sh "$SRC"/stop_launchd.sh "$DEST"/
  for f in state.json kiwoom_config.json kiwoom_journal.jsonl universe_today.json universe_log.csv nq30_arm.txt; do
    if [ -f "$SRC/$f" ] && [ ! -f "$DEST/$f" ]; then cp "$SRC/$f" "$DEST/"; fi
  done
fi

# 2) 실행 스크립트 (launchd 는 PATH 가 짧아서 경로를 고정)
cat > "$DEST/run_live.sh" <<RUN
#!/bin/bash
export PATH="$(dirname "$KW"):$(dirname "$PY"):/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$DEST"
"$PY" live.py --auto >> "$DEST/live.log" 2>&1
RUN
chmod +x "$DEST/run_live.sh"

# 3) launchd 등록: 한국시간 화~토 04:35(서머타임), 05:35(겨울) = 뉴욕 월~금 15:35 장 마감 직전
#    프로그램이 뉴욕 시각을 보고 맞는 쪽만 실행 (exec_mode=next_open 이면 22:35/23:35 를 쓰도록 직접 수정)
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DEST/run_live.sh</string></array>
  <key>StartCalendarInterval</key><array>
$(for d in 2 3 4 5 6; do for h in 4 5; do echo "    <dict><key>Weekday</key><integer>$d</integer><key>Hour</key><integer>$h</integer><key>Minute</key><integer>35</integer></dict>"; done; done)
  </array>
  <key>StandardOutPath</key><string>$DEST/launchd.out</string>
  <key>StandardErrorPath</key><string>$DEST/launchd.err</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

# 4) 아침 리포트: 한국시간 화~토 07:10 (미국 월~금 장 마감 후) 메일 + 텔레그램
MLABEL="com.nq30.morning"
MPLIST="$HOME/Library/LaunchAgents/$MLABEL.plist"
cat > "$DEST/run_morning.sh" <<RUN
#!/bin/bash
export PATH="$(dirname "$KW"):$(dirname "$PY"):/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$DEST"
"$PY" morning_report.py --send >> "$DEST/morning.log" 2>&1
RUN
chmod +x "$DEST/run_morning.sh"
cat > "$MPLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$MLABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DEST/run_morning.sh</string></array>
  <key>StartCalendarInterval</key><array>
$(for d in 2 3 4 5 6; do echo "    <dict><key>Weekday</key><integer>$d</integer><key>Hour</key><integer>7</integer><key>Minute</key><integer>10</integer></dict>"; done)
  </array>
  <key>StandardOutPath</key><string>$DEST/launchd_morning.out</string>
  <key>StandardErrorPath</key><string>$DEST/launchd_morning.err</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/$MLABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$MPLIST"

echo "설치 완료: $DEST"
echo "자동 실행: 한국시간 화~토 새벽 04:35 / 05:35 (뉴욕 15:35 장 마감 직전인 쪽만 실제 실행, 종가 LOC 매수)"
echo "실행 기록: $DEST/live.log"
echo "아침 리포트: 한국시간 화~토 07:10 메일·텔레그램 (기록 $DEST/morning.log)"
if [ -f "$DEST/nq30_arm.txt" ]; then echo "허용 토큰 있음 → 실주문"; else echo "허용 토큰 없음 → 미리보기만 (실주문 시작 시 토큰 생성)"; fi

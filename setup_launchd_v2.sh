#!/bin/bash
# 2026-11-27: NQ30 = 폐장 25분 전, NQ60 = 폐장 20분 전 자동 실행 등록 (조기폐장일 포함)
#   실행: bash ~/nq30_quant/setup_launchd_v2.sh      (코드는 복사하지 않고 자동 실행 일정만 바꿈)
# 한국시간 화~토 아래 시각에 깨워 주고, 프로그램이 그날 실제 폐장 시각을 보고 맞는 회차만 실행한다
#   정상 폐장 16:00 ET : 겨울 05:35/05:40, 서머타임 04:35/04:40
#   조기폐장 13:00 ET : 겨울 02:35/02:40, 서머타임 01:35/01:40
set -e
DEST="$HOME/nq30_quant"
mkdir -p "$HOME/Library/LaunchAgents"
reg() {   # $1=label $2=script $3=minute $4=out prefix
  local PLIST="$HOME/Library/LaunchAgents/$1.plist"
  cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$1</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DEST/$2</string></array>
  <key>StartCalendarInterval</key><array>
$(for d in 2 3 4 5 6; do for h in 1 2 4 5; do echo "    <dict><key>Weekday</key><integer>$d</integer><key>Hour</key><integer>$h</integer><key>Minute</key><integer>$3</integer></dict>"; done; done)
  </array>
  <key>StandardOutPath</key><string>$DEST/$4.out</string>
  <key>StandardErrorPath</key><string>$DEST/$4.err</string>
</dict></plist>
PL
  launchctl bootout "gui/$(id -u)/$1" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo "등록: $1 → 매일 ${3}분 회차 ($2)"
}
reg com.nq30.runner run_live.sh 35 launchd
# 2026-11-30: bin 계좌 NQ60 제거 (NQ60 은 k2 계좌에서 운용) → 등록하지 않음
echo "NQ30: 폐장 25분 전 (기록 $DEST/live.log)"

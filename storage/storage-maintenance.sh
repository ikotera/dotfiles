#!/bin/bash
# 内蔵 SSD の自動整理と容量レポート（launchd で1時間ごと: com.ikotera.storage-maintenance）
# 毎回（軽い処理）:
#   - 空きが EMERGENCY_GB 未満なら、cargo の build-dir（~/.cargo/build.noindex）の workspace を
#     最後に使ったのが古い順に、空きが EMERGENCY_TARGET_GB 以上になるまで削除する
#     （直近 ACTIVE_MIN 分以内に更新された workspace はビルド中とみなして残す）
# 1日1回（du を伴う処理）:
#   - build-dir: 14日使っていない workspace、20GB 超の workspace、
#     使い捨てフォルダ（Hermes の scratch・TMPDIR）から作られて SCRATCH_IDLE_DAYS 日使っていない workspace を削除
#   - ~/Github 配下の target: 30日使っていないものを削除
#   - 容量の大きい場所をログに記録し、空きが FREE_WARN_GB 未満なら通知する
# どれも再ビルド・再ダウンロードで戻るものだけを消す。
set -uo pipefail

BUILD_DIR="$HOME/.cargo/build.noindex"
BUILD_IDLE_DAYS=${BUILD_IDLE_DAYS:-14}
BUILD_CAP_GB=${BUILD_CAP_GB:-20}
SCRATCH_IDLE_DAYS=${SCRATCH_IDLE_DAYS:-2}
TARGET_IDLE_DAYS=${TARGET_IDLE_DAYS:-30}
EMERGENCY_GB=${EMERGENCY_GB:-40}
EMERGENCY_TARGET_GB=${EMERGENCY_TARGET_GB:-80}
ACTIVE_MIN=${ACTIVE_MIN:-30}
FREE_WARN_GB=${FREE_WARN_GB:-40}
LOG_DIR="$HOME/Library/Logs/storage-maintenance"
STAMP="$LOG_DIR/.last-daily"
mkdir -p "$LOG_DIR"
exec >>"$LOG_DIR/storage.log" 2>&1

now=$(date +%s)
free_gb() { echo $(( $(df -k /System/Volumes/Data | awk 'NR==2{print $4}') / 1048576 )); }

# 最後にビルドされた時刻（epoch）を返す。プロファイル配下（深さ2まで）の最新 mtime を使う。
# build-dir 導入後の target には .fingerprint が無く最終成果物だけなので、特定のサブフォルダには頼らない。
last_build() {
  find "$1" -mindepth 1 -maxdepth 2 -exec stat -f %m {} + 2>/dev/null | sort -n | tail -1 | grep . || echo "$now"
}

# workspace が使い捨てフォルダのソースから作られたか（deps の .d に載るソースのパスで判定）
from_scratch() {
  grep -rqs --include='*.d' -e "$HOME/.hermes/cache/scratch/" -e "/private/var/folders/" "$1"
}

# --- 毎回: 空きが少なければ古い workspace から消す ---
free=$(free_gb)
if [ "$free" -lt "$EMERGENCY_GB" ] && [ -d "$BUILD_DIR" ]; then
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') 緊急整理（空き ${free}GB） ==="
  for ws in "$BUILD_DIR"/*/*; do
    [ -d "$ws" ] && echo "$(last_build "$ws") $ws"
  done | sort -n | while read -r t ws; do
    [ "$(free_gb)" -ge "$EMERGENCY_TARGET_GB" ] && break
    if [ $(( (now - t) / 60 )) -lt "$ACTIVE_MIN" ]; then
      echo "残す: ${ws}（ビルド中の可能性）"
      continue
    fi
    echo "削除: ${ws}（$(( (now - t) / 3600 ))時間未使用）"
    rm -rf "$ws"
  done
  find "$BUILD_DIR" -mindepth 1 -maxdepth 1 -type d -empty -delete
  echo "空き: $(free_gb)GB"
fi

# --- 1日1回: 通常の整理とレポート ---
if [ -f "$STAMP" ] && [ $(( now - $(stat -f %m "$STAMP") )) -lt 82800 ]; then
  exit 0
fi
# ビルド中は触らない（印を付けないので、次の回にやり直す）
if [ -z "${IGNORE_BUSY:-}" ] && { pgrep -x cargo >/dev/null || pgrep -x rustc >/dev/null; }; then
  exit 0
fi
touch "$STAMP"
echo "=== $(date '+%Y-%m-%d %H:%M:%S') ==="

if true; then
  if [ -d "$BUILD_DIR" ]; then
    for ws in "$BUILD_DIR"/*/*; do
      [ -d "$ws" ] || continue
      idle=$(( (now - $(last_build "$ws")) / 86400 ))
      size_gb=$(( $(du -sk "$ws" | cut -f1) / 1048576 ))
      reason=""
      if [ "$idle" -ge "$BUILD_IDLE_DAYS" ] || [ "$size_gb" -ge "$BUILD_CAP_GB" ]; then
        reason="${idle}日未使用, ${size_gb}GB"
      elif [ "$idle" -ge "$SCRATCH_IDLE_DAYS" ] && from_scratch "$ws"; then
        reason="使い捨てフォルダ由来, ${idle}日未使用, ${size_gb}GB"
      fi
      if [ -n "$reason" ]; then
        echo "削除: ${ws}（${reason}）"
        rm -rf "$ws"
      fi
    done
    find "$BUILD_DIR" -mindepth 1 -maxdepth 1 -type d -empty -delete
  fi

  while IFS= read -r tag; do
    t="$(dirname "$tag")"
    idle=$(( (now - $(last_build "$t")) / 86400 ))
    if [ "$idle" -ge "$TARGET_IDLE_DAYS" ]; then
      echo "削除: ${t}（${idle}日未使用, $(du -sh "$t" | cut -f1)）"
      rm -rf "$t"
    fi
  done < <(find "$HOME/Github" -maxdepth 5 -type f -name CACHEDIR.TAG -path '*/target/CACHEDIR.TAG' 2>/dev/null)
fi

# 容量レポート
for p in "$BUILD_DIR" "$HOME/Library/Caches" "$HOME/Library/Developer/CoreSimulator" \
         "$HOME/Library/Application Support/Claude/vm_bundles" "$HOME/.hermes/cache/scratch" \
         "$HOME/.cache/uv" "$HOME/.npm"; do
  [ -e "$p" ] && printf '%8s  %s\n' "$(du -sh "$p" 2>/dev/null | cut -f1)" "${p/#$HOME/~}"
done
xcrun simctl runtime list 2>/dev/null | grep -E 'Total Disk Images' | sed 's/^/  simulator: /'
free=$(free_gb)
echo "空き: ${free}GB"

if [ "$free" -lt "$FREE_WARN_GB" ]; then
  osascript -e "display notification \"空きが ${free}GB です。~/Library/Logs/storage-maintenance/storage.log を確認\" with title \"内蔵SSDの空き容量\""
fi

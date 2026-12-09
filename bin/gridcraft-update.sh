#!/usr/bin/env bash
# gridcraft-update: GridCraft の非公開フォーク ikotera/gridcraft を本家に追従させ、ビルドして
# /Applications/GridCraft Dev.app に入れる。本体はフォークの ikotera/update.sh で、ここはその入口。
# クローンが無ければ作る（origin = ikotera/gridcraft、upstream = storytold/gridcraft、作業ブランチ ikotera/main）。
# 引数はそのまま ikotera/update.sh に渡す（--no-sync / --no-install / --run ...）。
set -euo pipefail

DIR="${GRIDCRAFT_DIR:-$HOME/Github/GridCraft}"
if [ ! -d "$DIR/.git" ]; then
  echo "==> clone: ikotera/gridcraft -> $DIR"
  git clone https://github.com/ikotera/gridcraft.git "$DIR"
  git -C "$DIR" remote add upstream https://github.com/storytold/gridcraft.git
  git -C "$DIR" remote set-url --push upstream DISABLED
  git -C "$DIR" fetch -q upstream
  git -C "$DIR" switch -q ikotera/main
fi
exec "$DIR/ikotera/update.sh" "$@"

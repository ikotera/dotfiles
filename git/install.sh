#!/bin/bash
# git/install.sh — 全リポジトリ共通の Git フック（git/hooks）を有効にする（何度実行してもよい）
#
# やること:
#   1. git config --global core.hooksPath を git/hooks に設定する（別の値が既にあれば上書きせず止まる）
#   2. 非公開の追加パターン ~/.config/personal/leak-patterns.txt が無ければ、コメントだけの空の雛形を権限 600 で作る
#      （値は各マシンで利用者が書く。dotfiles は公開なので値をここに書かない）
# 詳細は git/hooks/README.md
set -euo pipefail

DOTFILES="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WANT="$DOTFILES/git/hooks"

cur="$(git config --global --get core.hooksPath || true)"
cur_abs="${cur/#\~/$HOME}"
if [ -z "$cur" ]; then
  git config --global core.hooksPath "$WANT"
  echo "設定: core.hooksPath = $WANT"
elif [ "$cur_abs" = "$WANT" ]; then
  echo "設定済み: core.hooksPath = $cur"
else
  echo "core.hooksPath に別の値があります: ${cur}（上書きしません。必要なら手で直してから再実行）" >&2
  exit 1
fi

PERSONAL="$HOME/.config/personal"
PATTERNS="$PERSONAL/leak-patterns.txt"
if [ ! -e "$PATTERNS" ]; then
  (umask 077 && mkdir -p "$PERSONAL" && cat >"$PATTERNS" <<'EOF'
# leakguard（dotfiles/git/hooks）が commit を拒否する追加パターン。1行1パターン（大文字小文字を区別しない部分一致）。
# 先頭が re: の行は正規表現。# で始まる行はコメント。このファイルは公開しない（権限 600）。
EOF
  )
  echo "作成: ${PATTERNS}（パターンを書き足す）"
fi
chmod 600 "$PATTERNS"
command -v gitleaks >/dev/null || echo "注意: gitleaks が無いと秘密情報の検査を省略します（brew install gitleaks）" >&2

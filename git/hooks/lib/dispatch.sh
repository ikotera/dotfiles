#!/bin/sh
# グローバル Git フックの入口（POSIX sh）。git/hooks/<フック名> から `dispatch.sh <フック名> 引数...` で呼ばれる。
#  1. pre-commit・commit-msg・pre-push では leakguard.py で検査する
#  2. pre-commit では、自分のリポジトリに scripts/check_registry があれば呼ぶ（正本の一覧と文書の食い違いの検査）
#  3. リポジトリ固有のフック（$(git rev-parse --git-common-dir)/hooks/<フック名>）が実行可能なら、
#     引数と標準入力ごと中継する（core.hooksPath をグローバルに設定すると .git/hooks は呼ばれなくなるため）
name=$1
shift
lib=$(cd "$(dirname "$0")" && pwd -P)
hooks_dir=$(dirname "$lib")
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
export PATH

local_hook() {
  common=$(git rev-parse --git-common-dir 2>/dev/null) || return 1
  h="$common/hooks/$name"
  [ -f "$h" ] && [ -x "$h" ] || return 1
  # 自分自身（このディレクトリ）を指していたら中継しない
  [ "$(cd "$common/hooks" 2>/dev/null && pwd -P)" = "$hooks_dir" ] && return 1
  printf '%s\n' "$h"
}

leakguard() {
  if command -v python3 >/dev/null 2>&1; then
    /usr/bin/env python3 -I "$lib/leakguard.py" "$@"
  else
    echo "leakguard: 警告: python3 が無いため検査を省略しました。" >&2
    return 0
  fi
}

# 正本の一覧（管理表など）を PLAN.md の外に持つプロジェクトの照合。規約は shared-references/dev/workflow.md の
# 「PLAN の外にある一覧」。他人のリポジトリのスクリプトは実行しない（origin が ikotera/* で、Git に入っている時だけ）
registry_check() {
  top=$(git rev-parse --show-toplevel 2>/dev/null) || return 0
  [ -x "$top/scripts/check_registry" ] || return 0
  case "$(git remote get-url origin 2>/dev/null)" in
    https://github.com/ikotera/* | git@github.com:ikotera/* | ssh://git@github.com/ikotera/*) ;;
    *) return 0 ;;
  esac
  git -C "$top" ls-files --error-unmatch scripts/check_registry >/dev/null 2>&1 || return 0
  "$top/scripts/check_registry" --staged
}

case "$name" in
  pre-commit)
    leakguard pre-commit || exit 1
    registry_check || exit 1
    ;;
  commit-msg)
    leakguard commit-msg "$1" || exit 1
    ;;
  pre-push)
    # 標準入力は検査とリポジトリ固有のフックの両方へ渡すため、いったん受け取る
    input=$(cat)
    [ -n "$input" ] && input="$input
"
    printf '%s' "$input" | leakguard pre-push "$@" || exit 1
    if h=$(local_hook); then
      printf '%s' "$input" | "$h" "$@"
      exit $?
    fi
    exit 0
    ;;
esac

if h=$(local_hook); then
  exec "$h" "$@"
fi
exit 0

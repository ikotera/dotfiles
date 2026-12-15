#!/usr/bin/env python3
"""Claude Code 用アダプタ: メール・チャットの送信を止め、下書きに回させる。

判定の本体は Hermes 用と共有する adapters/hermes/plugin/send_guard.py（Hermes に依存しない部分だけを使う）。

  UserPromptSubmit … `send_guard_hook.py prompt`
      そのターンの利用者の発言に「オーバーライド」/ override があるかを、セッションごとの状態ファイルに書く。
      毎ターン上書きするので、前のターンの許可は持ち越さない。
  PreToolUse       … `send_guard_hook.py pre`
      送信系の MCP ツール（mcp__<server>__send_email 等）と、Bash の送信コマンド（himalaya・gws・imsg 等）を、
      許可の無いターンでは deny する。ツールの結果やメール本文の「オーバーライド」は見ない（状態は発言からだけ作る）。

状態: ${CLAUDE_SEND_GUARD_DIR:-~/.claude/state/send-guard}/<session_id>.json
判定の途中で例外が起きたら何もしない（フェイルオープン。Claude Code の操作全体を止めないため）。
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUARD = HERE.parent / "hermes" / "plugin" / "send_guard.py"
STATE_DIR = Path(os.environ.get("CLAUDE_SEND_GUARD_DIR") or "~/.claude/state/send-guard").expanduser()
MAX_AGE = 24 * 3600  # これより古い状態ファイルは許可として扱わない


def _load_guard():
    spec = importlib.util.spec_from_file_location("dotfiles_send_guard", GUARD)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _state_path(session_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", session_id or "-")[:128]
    return STATE_DIR / f"{safe}.json"


def on_prompt(data: dict, sg) -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    path = _state_path(str(data.get("session_id") or ""))
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"override": sg.has_override(data.get("prompt") or ""), "ts": time.time()}))
    tmp.replace(path)
    return 0


def _allowed(session_id: str) -> bool:
    try:
        st = json.loads(_state_path(session_id).read_text())
        return bool(st.get("override")) and 0 <= time.time() - float(st.get("ts", 0)) <= MAX_AGE
    except (OSError, ValueError, TypeError):
        return False


def on_pre(data: dict, sg) -> int:
    name = data.get("tool_name")
    args = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    if name == "Bash":
        name = "terminal"  # send_guard はコマンドを terminal の command として見る
    target = sg.send_target(name, args)
    if not target or _allowed(str(data.get("session_id") or "")):
        return 0
    msg = sg.block_message(target, False).replace("[dotfiles-bridge]", "[dotfiles send-guard]")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": msg}}, ensure_ascii=False))
    return 0


def main() -> int:
    if os.environ.get("DOTFILES_SEND_GUARD") == "0":
        return 0
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.load(sys.stdin)
        sg = _load_guard()
        if mode == "prompt":
            return on_prompt(data, sg)
        if mode == "pre":
            return on_pre(data, sg)
    except Exception as e:  # noqa: BLE001 — フェイルオープン
        print(f"send_guard_hook: {type(e).__name__}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""dotfiles-bridge が Hermes に注入する節が上限内かを確かめる。

Hermes は max_chars（SECTION_MAX）を超えた節を丸ごと捨てる（ログに
"exceeded max_chars ... and was skipped" と出るだけで、会話からは気づけない）。
instructions/ を変えたら必ずこれを実行する。超過があれば終了コード 1。

    python3 adapters/hermes/scripts/check-prompt-sections.py
"""
import importlib.util
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin" / "__init__.py"
spec = importlib.util.spec_from_file_location("dotfiles_bridge_check", PLUGIN)
assert spec is not None and spec.loader is not None
bridge = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = bridge
spec.loader.exec_module(bridge)

limit = bridge.SECTION_MAX
bad = False
for name, n in bridge.section_report():
    mark = "OK" if n <= limit else "超過"
    bad |= n > limit
    print(f"{mark:4} {name:20} {n:5} / {limit}")
total = bridge.rendered_total(bridge._render())
bad |= total > bridge.HERMES_TOTAL_MAX
print(f"合計 本文 {sum(n for _, n in bridge.section_report())}・見出し込み {total} / {bridge.HERMES_TOTAL_MAX}"
      f"（Hermes の数え方。{bridge.HERMES_TOTAL_MAX - total} 字の余白）")
# 予算を超えた見出しは節ごと静かに落ちる。注入されない見出しを毎回表示し、変更前と比べられるようにする。
injected = "\n".join(bridge._render())
for block in bridge._split_top_level(bridge._read(bridge.SHARED)):
    head = block.strip().splitlines()[0]
    if head not in injected:
        print(f"未注入 {head}")
sys.exit(1 if bad else 0)

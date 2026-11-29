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
print(f"合計 {sum(n for _, n in bridge.section_report())}（目安 {bridge.TOTAL_BUDGET + 600} 前後）")
sys.exit(1 if bad else 0)

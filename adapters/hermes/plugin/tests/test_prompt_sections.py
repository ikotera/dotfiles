"""注入する節がどれも Hermes の上限（SECTION_MAX）を超えないことを確かめる。

超えた節は Hermes が丸ごと捨てるため、実ファイルと、長い規約を与えた場合の両方で確かめる。
"""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bridge_sections_test", ROOT / "__init__.py")
assert spec is not None and spec.loader is not None
bridge = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = bridge
spec.loader.exec_module(bridge)


class SectionLimitTest(unittest.TestCase):
    def test_real_files_fit(self):
        for name, n in bridge.section_report():
            self.assertLessEqual(n, bridge.SECTION_MAX, name)

    def test_long_shared_fits(self):
        body = "\n\n".join(f"# 規約{i}\n" + "あ" * 1900 for i in range(8))
        with tempfile.TemporaryDirectory() as d:
            shared = Path(d) / "shared.md"
            shared.write_text(body, encoding="utf-8")
            with patch.object(bridge, "SHARED", shared):
                for part in bridge._render():
                    self.assertLessEqual(len(part), bridge.SECTION_MAX)


if __name__ == "__main__":
    unittest.main()

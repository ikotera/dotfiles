"""言語リマインド（transform_tool_result）と英語回答の検出（post_llm_call）。実際の設定や HOME には触れない。"""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bridge_lang_test", ROOT / "__init__.py")
assert spec is not None and spec.loader is not None
bridge = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = bridge
spec.loader.exec_module(bridge)
EN = "This is an English paragraph about the system design and its tradeoffs. " * 40


class ReminderTest(unittest.TestCase):
    def setUp(self):
        bridge._lang_state.clear()
        bridge._lang_drift.clear()

    def run_calls(self, n, result="ok", **kw):
        return [bridge._language_reminder(tool_name="x", result=result, session_id="s", task_id="t", **kw)
                for _ in range(n)]

    def test_every_eighth_call(self):
        out = self.run_calls(16)
        self.assertEqual([i + 1 for i, o in enumerate(out) if o], [8, 16])
        self.assertTrue(out[7].endswith(bridge._LANG_NOTE))

    def test_long_english_result_and_min_gap(self):
        out = self.run_calls(7, result=EN)
        # 初回の 5 回目から付き、直後の 5 回は空く
        self.assertEqual([i + 1 for i, o in enumerate(out) if o], [5])

    def test_short_or_japanese_result_is_untouched(self):
        self.assertEqual(self.run_calls(5, result="あ" * 3000), [None] * 5)
        bridge._lang_state.clear()
        self.assertEqual(self.run_calls(4, result="short"), [None] * 4)

    def test_json_object_stays_json(self):
        out = self.run_calls(8, result=json.dumps({"a": "日本語", "b": 1}))[7]
        parsed = json.loads(out)
        self.assertEqual((parsed["a"], parsed["b"]), ("日本語", 1))
        self.assertEqual(parsed[bridge._LANG_NOTE_KEY], bridge._LANG_NOTE)

    def test_non_object_json_and_non_str_untouched(self):
        self.assertEqual(self.run_calls(8, result="[1, 2]")[7], None)
        self.assertIsNone(bridge._language_reminder(result={"a": 1}, session_id="m", task_id="t"))

    def test_subagent_and_disabled(self):
        for _ in range(8):
            self.assertIsNone(bridge._language_reminder(result="ok", session_id="c", task_id="sa-0-0123abcd"))
        with patch.dict(os.environ, {"DOTFILES_HERMES_LANG_REMINDER": "0"}):
            self.assertEqual(self.run_calls(8), [None] * 8)

    def test_fail_open(self):
        with patch.object(bridge, "_top_level", side_effect=RuntimeError):
            self.assertIsNone(bridge._language_reminder(result="ok", session_id="e", task_id="t"))


class DriftTest(unittest.TestCase):
    def setUp(self):
        bridge._lang_drift.clear()

    def test_ratio_ignores_code(self):
        ja = "これは日本語の説明です。" * 30 + "\n```\n" + "english code " * 100 + "\n```\n`inline code`"
        ratio, n = bridge._ja_ratio(ja, strip_code=True)
        self.assertGreater(ratio, 0.9)

    def test_english_answer_logged_and_notified_once(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bridge, "_hermes_home", return_value=Path(tmp)):
            bridge._detect_language_drift(session_id="s1", assistant_response=EN, task_id="t")
            log = (Path(tmp) / "logs" / "language-drift.log").read_text(encoding="utf-8")
            self.assertIn("session=s1", log)
            self.assertNotIn("English paragraph", log)
            first = bridge._notify_language(session_id="s1", task_id="t")
            self.assertEqual(first["context"], bridge._LANG_AFTER_DRIFT)
            # 強めの文は一度だけ。以降は毎ターンの通常の一行に戻る
            self.assertEqual(bridge._notify_language(session_id="s1", task_id="t")["context"], bridge._LANG_TURN)

    def test_every_turn_notice_top_level_only(self):
        self.assertEqual(bridge._notify_language(session_id="n", task_id="t")["context"], bridge._LANG_TURN)
        self.assertIsNone(bridge._notify_language(session_id="n", task_id="sa-0-0123abcd"))
        self.assertIsNone(bridge._notify_language(session_id="n", parent_session_id="p"))
        with patch.dict(os.environ, {"DOTFILES_HERMES_LANG_REMINDER": "0"}):
            self.assertIsNone(bridge._notify_language(session_id="n", task_id="t"))

    def test_japanese_short_subagent_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bridge, "_hermes_home", return_value=Path(tmp)):
            bridge._detect_language_drift(session_id="a", assistant_response="日本語" * 300, task_id="t")
            bridge._detect_language_drift(session_id="b", assistant_response="short english", task_id="t")
            bridge._detect_language_drift(session_id="c", assistant_response=EN, task_id="t", parent_session_id="p")
            self.assertFalse(bridge._lang_drift)
            self.assertFalse((Path(tmp) / "logs").exists())


if __name__ == "__main__":
    unittest.main()

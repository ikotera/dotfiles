#!/usr/bin/env python3
"""Agent Reach（Panniantong/Agent-Reach）の手元の改変を、インストール済みのパッケージに当てる。

`agent-reach update` や `uv tool upgrade` で元に戻るので、そのたびに実行する（何度実行してもよい）。

使い方: agent-reach-patch [--update] [--check] [--rate-limit-seconds N]
  --update               先に `agent-reach update` を実行してから当てる
  --check                当たっているかを表示するだけ（書き換えない）
  --rate-limit-seconds   429 を受けたあとチャネルを止める秒数（既定 600。上流は 3600）

改変の内容:
  1. runtime/dispatch.py: RATE_LIMIT_SECONDS を上流の 3600 から N 秒へ。
  2. channels/youtube.py（1.6.3 以降の「1本だけ選んで取る」上流の処理を使う）:
     - subtitle の既定の言語を `orig`（動画の元の言語）にする。上流の既定は中国語・英語を優先し、
       日本語の動画でも英語の字幕があればそちらを返す。
     - read の raw に元の言語（language）、subtitle の raw に auto・original_language を入れる。
上流の書き方が変わって目印が見つからないときは、何も書き換えずに止まる。
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MARK = "dotfiles-patch"

ORIGINAL_FN = '''

def _original_track(info: dict):
    """dotfiles-patch: 動画の元の言語の字幕を1本選ぶ（人が付けた字幕 → 自動字幕）。無ければ None。"""
    manual = {k for k, v in (info.get("subtitles") or {}).items() if k != "live_chat" and v}
    auto = {k for k, v in (info.get("automatic_captions") or {}).items() if v}
    orig = (info.get("language") or "").strip()
    found = []
    if orig:
        base = orig.split("-")[0]
        found.append((orig, False))
        found += [(k, False) for k in sorted(manual) if k != orig and k.split("-")[0] == base]
        found += [(orig + "-orig", True), (orig, True)]
    found += [(k, True) for k in sorted(auto) if k.endswith("-orig")]
    if len(manual) == 1:
        found.append((next(iter(manual)), False))
    return next(((code, is_auto) for code, is_auto in found if code in (auto if is_auto else manual)), None)
'''


def package_dir() -> Path:
    tools = subprocess.run(["uv", "tool", "dir"], capture_output=True, text=True, check=True).stdout.strip()
    hits = sorted(Path(tools, "agent-reach").glob("lib/python*/site-packages/agent_reach"))
    if not hits:
        sys.exit("agent-reach が uv tool に見つからない（uv tool install で入れてから実行する）")
    return hits[-1]


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"目印が見つからない（上流の変更の可能性）: {label}")
    return text.replace(old, new)


def patch_dispatch(text: str, seconds: int) -> str:
    pat = re.compile(r"^RATE_LIMIT_SECONDS = \d+.*$", re.M)
    if len(pat.findall(text)) != 1:
        raise SystemExit("目印が見つからない（上流の変更の可能性）: RATE_LIMIT_SECONDS")
    return pat.sub(f"RATE_LIMIT_SECONDS = {seconds}  # {MARK}: upstream 3600", text)


def patch_youtube(text: str) -> str:
    if MARK in text:
        return text
    compiled = "    patterns = _compile_lang_patterns(wanted) if compiled is None else compiled\n"
    last = "    for code in _match_langs(patterns, list(auto)):\n        return code, True\n    return None\n"
    has_orig = 'any(w.lower() == "orig" for w in wanted)'
    pick = "\n\ndef _pick_subtitle_track("
    for label, old, new in (
        ("_RAW_KEYS", '"tags", "categories")', '"tags", "categories", "language")'),
        ("_DEFAULT_LANGS", '_DEFAULT_LANGS = "zh-Hans,zh,en,en-orig"',
         f'_DEFAULT_LANGS = "orig"  # {MARK}: upstream zh-Hans,zh,en,en-orig'),
        ("subtitle lang help", '"preferred languages, comma separated; by default falls back to the spoken language"',
         '"preferred languages, comma separated; orig (default) = the video\'s original language"'),
        ("_pick_subtitle_track", pick, ORIGINAL_FN + pick),
        ("_pick_subtitle_track の先頭", compiled,
         '    if wanted and wanted[0].lower() == "orig" and (track := _original_track(info)):\n        return track\n' + compiled),
        ("_pick_subtitle_track の末尾", last,
         last.replace("return None", f"return _original_track(info) if {has_orig} else None")),
        ("subtitle raw", 'raw={"lang": code})',
         'raw={"lang": code, "auto": automatic, "original_language": info.get("language")})'),
    ):
        text = replace_once(text, old, new, label)
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--rate-limit-seconds", type=int, default=600)
    args = ap.parse_args()

    if args.update and not args.check:
        out = subprocess.run(["agent-reach", "update"], capture_output=True, text=True)
        try:
            res = json.loads(out.stdout.strip().splitlines()[-1])
            print(f"agent-reach update: ok={res.get('ok')} error={res.get('error')}")
        except (ValueError, IndexError):
            print(out.stdout, out.stderr, sep="\n")

    pkg = package_dir()
    files = {
        pkg / "runtime" / "dispatch.py": lambda t: patch_dispatch(t, args.rate_limit_seconds),
        pkg / "channels" / "youtube.py": patch_youtube,
    }
    # 先に全部を組み立て、目印が1つでも見つからなければどのファイルも書き換えない
    planned = []
    for path, fn in files.items():
        old = path.read_text(encoding="utf-8")
        new = fn(old)
        compile(new, str(path), "exec")
        planned.append((path, old, new))
    for path, old, new in planned:
        name = path.relative_to(pkg)
        if args.check:
            print(f"{name}: {'patched' if MARK in old else 'NOT patched'}")
        elif new != old:
            path.write_text(new, encoding="utf-8")
            print(f"{name}: patched")
        else:
            print(f"{name}: already patched")


if __name__ == "__main__":
    main()

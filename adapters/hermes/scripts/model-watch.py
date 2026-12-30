#!/usr/bin/env python3
"""model-watch.py — 設定中のモデルより新しい版が使えるようになったら、更新の候補を1回だけ出力する。

cron「model-watch」（毎日）用。候補がなければ {"wakeAgent": false} を出し、AI を動かさずに終わる。候補があるときだけ
エージェントが cron/model-watch.md に従って利用者に尋ねる。このスクリプトは設定を書き換えない。
- 比べる対象: ~/.hermes/config.yaml のメイン・予備・サブエージェントの各ルート・裏方処理
- 版の比較は同じ系統（opus・sonnet・sol など）の中だけで行う。初めて見る系統は「新しい系統」として知らせる
- 一度知らせた組は cache/model-watch-state.json に記録し、繰り返さない（--dry-run は記録しない）
"""
import json, os, re, subprocess, sys
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
PY = HOME / "hermes-agent" / "venv" / "bin" / "python"
STATE = HOME / "cache" / "model-watch-state.json"
CLAUDE, CODEX = "claude-subscription-directsdk-experimental", "openai-codex"
# 別のモデルで代用中の系統。設定には現れないが、ここの版より新しいものが出たら知らせる
HELD = [("fable ルート（今は Opus で代用中。Fable に戻すかの判断）", CLAUDE, "claude-fable-5-2[1m]")]
FAIL_LIMIT = 3  # 一覧の取得に続けて失敗したら知らせる回数（一時的な通信の失敗では騒がない）
COLLECT = r"""
import json, sys, yaml
from hermes_cli.models import provider_model_ids
out = {'models': {}, 'config': yaml.safe_load(open(sys.argv[1], encoding='utf-8'))}
for p in sys.argv[2:]:
    try: out['models'][p] = sorted(provider_model_ids(p) or [])
    except Exception: out['models'][p] = []
print('@@' + json.dumps(out, default=str))
"""


def parse(model):
    """'claude-opus-5-6[1m]' -> ('opus', (5, 6))、'gpt-6.2-sol' -> ('sol', (6, 2))。形が違えば None。"""
    m = re.fullmatch(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?(?:\[1m\])?", model)
    if m:
        return m[1], (int(m[2]), int(m[3] or 0))
    m = re.fullmatch(r"gpt-(\d+)(?:\.(\d+))?-([a-z]+)", model)  # -900k などの派生は数えない
    return (m[3], (int(m[1]), int(m[2] or 0))) if m else None


def configured(cfg):
    """設定中と代用中の (用途, provider, model) を列挙する。"""
    yield from HELD
    main = cfg.get("model") or {}
    yield "メイン", main.get("provider"), main.get("default")
    for f in cfg.get("fallback_providers") or []:
        yield "メインの予備", f.get("provider"), f.get("model")
    dele = cfg.get("delegation") or {}
    for f in dele.get("fallback_providers") or []:
        yield "サブエージェント共通の予備", f.get("provider"), f.get("model")
    for o in ((dele.get("backends") or {}).get("model_map") or {}).get("options") or []:
        yield o["name"], o.get("provider"), o.get("model")
        for f in o.get("fallback_providers") or []:
            yield f"{o['name']} の予備", f.get("provider"), f.get("model")
    for name, a in (cfg.get("auxiliary") or {}).items():
        if isinstance(a, dict):
            yield f"裏方処理 {name}", a.get("provider"), a.get("model")


def compare(cfg, models):
    """(更新候補 {(現在, 新): [用途]}, 使える系統の集合) を返す。"""
    newest, families = {}, set()
    for provider, ids in models.items():
        for mid in ids:
            p = parse(mid)
            if not p:
                continue
            families.add(f"{provider}:{p[0]}")
            key = (provider, p[0])
            if key not in newest or p[1] > newest[key][0]:
                newest[key] = (p[1], mid)
    updates = {}
    for use, provider, model in configured(cfg):
        p = parse(model or "")
        new = newest.get((provider, p[0])) if p else None
        if new and new[0] > p[1]:
            updates.setdefault((model, new[1]), []).append(use)
    return updates, families


def message(updates, new_families):
    lines = ["## 更新の候補", ""]
    if updates:
        lines += ["| 現在 | 新しい版 | 使っている場所 |", "|---|---|---|"]
        lines += [f"| `{a}` | `{b}` | {'、'.join(uses)} |" for (a, b), uses in updates.items()]
        lines.append("")
    if new_families:
        lines += ["新しい系統（今のルートでは未使用）: " + "、".join(f"`{f.split(':')[1]}`" for f in new_families), ""]
    return "\n".join(lines)


def main():
    dry = "--dry-run" in sys.argv
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    try:
        r = subprocess.run([str(PY), "-c", COLLECT, str(HOME / "config.yaml"), CLAUDE, CODEX],
                           capture_output=True, text=True, timeout=180, cwd=str(HOME / "hermes-agent"))
        data = json.loads(next(l for l in r.stdout.splitlines() if l.startswith("@@"))[2:])
        missing = [p for p, ids in data["models"].items() if not ids]
    except (StopIteration, ValueError, OSError, subprocess.TimeoutExpired):
        data, missing = None, [CLAUDE, CODEX]

    state["failures"] = state.get("failures", 0) + 1 if missing else 0
    out = []
    if state["failures"] == FAIL_LIMIT:
        out.append(f"モデル一覧の取得に{FAIL_LIMIT}回続けて失敗しました（{'、'.join(missing)}）。新しいモデルを検知できていません。")
    if data:
        updates, families = compare(data["config"], data["models"])
        notified, known = set(state.get("notified", [])), set(state.get("families", []))
        fresh = {k: v for k, v in updates.items() if f"{k[0]}->{k[1]}" not in notified}
        # その provider の系統を初めて記録する回は、基準を作るだけで知らせない
        seen_providers = {f.split(":")[0] for f in known}
        new_families = sorted(f for f in families - known if f.split(":")[0] in seen_providers)
        if fresh or new_families:
            out.append(message(fresh, new_families))
        state["notified"] = sorted(notified | {f"{a}->{b}" for a, b in fresh})
        state["families"] = sorted(known | families)
    print("\n\n".join(out) if out else json.dumps({"wakeAgent": False}))
    if not dry:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STATE)


if __name__ == "__main__":
    main()

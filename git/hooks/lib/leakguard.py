#!/usr/bin/env python3
"""leakguard — グローバル Git フックの検査本体（dispatch.sh から `python3 -I` で呼ぶ）。

使い方:
  leakguard.py pre-commit            ステージ内容を検査する
  leakguard.py commit-msg <file>     コミットメッセージを検査する
  leakguard.py pre-push <remote> <url>  標準入力（pre-push の形式）で渡された push 内容の作者メールを検査する

検出パターンの「値」はこのファイルに書かない（dotfiles は公開リポジトリ）。値は実行時に
非公開の ~/.config/personal/profile.md と ~/.config/personal/leak-patterns.txt、$HOME から作る。
拒否メッセージには一致した値を出さず、ファイル名・行番号・パターンの種類だけを出す。
"""
import os
import re
import subprocess
import sys
import unicodedata

NOREPLY = "12778786+ikotera@users.noreply.github.com"
OWN_REMOTE_RE = re.compile(r"github\.com[:/]+ikotera/", re.I)
PERSONAL_DIR = os.path.expanduser("~/.config/personal")
PROFILE = os.path.join(PERSONAL_DIR, "profile.md")
LEAK_PATTERNS = os.path.join(PERSONAL_DIR, "leak-patterns.txt")
BIG_FILE = 5 * 1024 * 1024
SCAN_BINARY_LIMIT = 32 * 1024 * 1024
MAX_REPORT = 40

# ---------------------------------------------------------------- 共通

def eprint(*a):
    print(*a, file=sys.stderr)


def git(*args, inp=None):
    """git を実行し (returncode, stdout bytes) を返す。"""
    r = subprocess.run(["git", *args], input=inp, stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL)
    return r.returncode, r.stdout


def git_text(*args):
    rc, out = git(*args)
    if rc != 0:
        return None
    return out.decode("utf-8", "replace").strip()


def scope_of(url=None, use_origin=True):
    """own: ikotera/* か origin なし（個人情報・作者・ファイル種別を厳しく検査）/ other: それ以外。"""
    forced = git_text("config", "--get", "leakguard.scope")
    if forced in ("own", "other"):
        return forced
    if url is None and use_origin:
        url = git_text("remote", "get-url", "origin")
        if url is None:
            return "own"
    return "own" if url and OWN_REMOTE_RE.search(url) else "other"


def norm(s):
    if s.isascii():
        return s.lower()
    return unicodedata.normalize("NFKC", s).casefold()


def kata_to_hira(s):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)

# ---------------------------------------------------------------- パターン

STOPWORDS = {"なし", "無し", "あり", "有り", "不明", "未定", "日本", "日本国", "none", "n/a", "null", "-"}


class Pattern:
    def __init__(self, regex, kind):
        self.regex = regex
        self.kind = kind


def literal_regex(needle, boundary):
    n = norm(needle)
    body = re.escape(n)
    if n.isdigit():
        return r"(?<!\d)" + body + r"(?!\d)"
    if boundary and n.isascii():
        if n[:1].isalnum():
            body = r"(?<![0-9a-z])" + body
        if n[-1:].isalnum():
            body = body + r"(?![0-9a-z])"
    return body


def usable(value):
    v = norm(value).strip()
    if not v or v in STOPWORDS:
        return False
    if v.isdigit():
        return len(v) >= 6
    if v.isascii():
        return len(v) >= 4
    return len(v) >= 3


def profile_patterns():
    """profile.md の `- 項目: 値` から、識別に使える値だけを取り出す。"""
    try:
        with open(PROFILE, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    kv = {}
    for line in lines:
        m = re.match(r"^\s*[-*]\s*(?:\*\*)?([^:：]{1,40}?)(?:\*\*)?\s*[:：]\s*(.*?)\s*$", line)
        if m and m.group(2):
            kv.setdefault(m.group(1).strip(), m.group(2).strip())
    out = []  # (値, 種類)

    def add(value, kind):
        if value and usable(value):
            out.append((value, kind))

    # 氏名: 各部分（短すぎるものは usable で落ちる）と、姓名を続けた形
    sei, mei = kv.get("姓", ""), kv.get("名", "")
    sei_k, mei_k = kv.get("姓カナ", ""), kv.get("名カナ", "")
    sei_r, mei_r = kv.get("姓（ローマ字）", ""), kv.get("名（ローマ字）", "")
    for v in (sei, mei, sei_k, mei_k, sei_r, mei_r):
        add(v, "氏名")
    for a, b in ((sei, mei), (sei_k, mei_k)):
        if a and b:
            for sep in ("", " "):
                add(a + sep + b, "氏名")
                add(kata_to_hira(a + sep + b), "氏名")
    if sei_r and mei_r:
        add(mei_r + " " + sei_r, "氏名")
        add(sei_r + " " + mei_r, "氏名")
    for key, value in kv.items():
        if key in ("姓", "名", "姓カナ", "名カナ", "姓（ローマ字）", "名（ローマ字）"):
            continue
        if "メール" in key:
            add(value, "メールアドレス")
        elif "電話" in key:
            add(value, "電話番号")
            d = re.sub(r"\D", "", value)
            if len(d) == 11:
                add(f"{d[:3]}-{d[3:7]}-{d[7:]}", "電話番号")
            elif len(d) == 10:
                add(f"{d[:2]}-{d[2:6]}-{d[6:]}", "電話番号")
        elif "郵便番号" in key:
            d = re.sub(r"\D", "", value)
            add(d, "郵便番号")
            if len(d) == 7:
                add(f"{d[:3]}-{d[3:]}", "郵便番号")
        elif "生年月日" in key:
            d = re.sub(r"\D", "", value)
            add(d, "生年月日")
            if len(d) == 8:
                for sep in ("-", "/", "."):
                    add(f"{d[:4]}{sep}{d[4:6]}{sep}{d[6:]}", "生年月日")
        elif "番地" in key or "建物" in key:
            add(value, "住所")
        elif key.startswith("勤務先"):
            add(value, "勤務先")
        elif "口座番号" in key:
            add(value, "口座番号")
        elif "口座名義" in key:
            add(value, "口座名義")
    return out


def load_patterns():
    pats = []
    home = os.environ.get("HOME", "")
    parts = [p for p in home.split("/") if p]
    if len(parts) >= 2 and len(parts[-1]) >= 3:
        pats.append(Pattern(re.compile(re.escape(norm(home))), "ホームディレクトリの絶対パス"))
    try:
        with open(LEAK_PATTERNS, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                kind = f"leak-patterns.txt の {i} 行目"
                try:
                    if s.startswith("re:"):
                        pats.append(Pattern(re.compile(s[3:], re.I), kind))
                    else:
                        pats.append(Pattern(re.compile(re.escape(norm(s))), kind))
                except re.error:
                    eprint(f"leakguard: {kind} の正規表現が不正なので無視します")
    except OSError:
        pass
    for value, kind in profile_patterns():
        pats.append(Pattern(re.compile(literal_regex(value, True)), f"profile.md の{kind}"))
    return pats


class Matcher:
    def __init__(self, pats):
        self.pats = pats
        self.any = re.compile("|".join(f"(?:{p.regex.pattern})" for p in pats)) if pats else None

    def kinds(self, text):
        if self.any is None:
            return []
        t = norm(text)
        if not self.any.search(t):
            return []
        return sorted({p.kind for p in self.pats if p.regex.search(t)})

# ---------------------------------------------------------------- ステージ内容

def unquote_path(p):
    if len(p) >= 2 and p[0] == '"' and p[-1] == '"':
        b = p[1:-1].encode("latin-1", "backslashreplace")
        try:
            return b.decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
        except Exception:
            return p[1:-1]
    return p


def staged_entries():
    """[(status, new_sha, path)]。リネームは移動先のパス。"""
    rc, out = git("diff", "--cached", "--raw", "-z", "-M", "--no-abbrev", "--no-ext-diff")
    if rc != 0:
        return []
    toks = out.split(b"\0")
    res = []
    i = 0
    while i < len(toks):
        head = toks[i].decode("utf-8", "replace")
        if not head.startswith(":"):
            i += 1
            continue
        f = head[1:].split()
        status = f[4][:1]
        if status in ("R", "C"):
            path = toks[i + 2].decode("utf-8", "replace")
            i += 3
        else:
            path = toks[i + 1].decode("utf-8", "replace")
            i += 2
        res.append((status, f[3], path))
    return res


def binary_paths():
    rc, out = git("diff", "--cached", "--numstat", "-z", "-M", "--no-ext-diff")
    res = set()
    if rc != 0:
        return res
    toks = out.split(b"\0")
    i = 0
    while i < len(toks):
        t = toks[i].decode("utf-8", "replace")
        if not t:
            i += 1
            continue
        a, _d, rest = (t.split("\t", 2) + ["", ""])[:3]
        if rest == "":  # リネーム: 次の2つが元と先
            path = toks[i + 2].decode("utf-8", "replace") if i + 2 < len(toks) else ""
            i += 3
        else:
            path = rest
            i += 1
        if a == "-":
            res.add(path)
    return res


def added_lines():
    """ステージで追加される行を (path, lineno, text) で返す。"""
    rc, out = git("-c", "core.quotePath=false", "diff", "--cached", "-M", "-U0", "--no-color",
                  "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/")
    if rc != 0:
        return
    path, lineno, in_header = None, 0, False
    for raw in out.split(b"\n"):
        line = raw.decode("utf-8", "replace")
        if line.startswith("diff --git "):
            path, in_header = None, True
            continue
        if in_header:
            if line.startswith("+++ "):
                p = line[4:]
                path = None if p == "/dev/null" else unquote_path(p)
                if path and path.startswith("b/"):
                    path = path[2:]
            elif line.startswith("@@"):
                in_header = False
            else:
                continue
        if line.startswith("@@"):
            m = re.match(r"@@ -\S+ \+(\d+)", line)
            lineno = int(m.group(1)) if m else 0
            continue
        if line.startswith("+") and path:
            yield path, lineno, line[1:]
            lineno += 1


def blob_info(shas):
    """{sha: size}"""
    if not shas:
        return {}
    rc, out = git("cat-file", "--batch-check", inp=("\n".join(shas) + "\n").encode())
    res = {}
    for l in out.decode().splitlines():
        p = l.split()
        if len(p) == 3 and p[2].isdigit():
            res[p[0]] = int(p[2])
    return res


def blob_text(sha):
    rc, out = git("cat-file", "blob", sha)
    if rc != 0:
        return ""
    return out[:SCAN_BINARY_LIMIT].decode("utf-8", "replace")

# ---------------------------------------------------------------- ファイルの種類

EXT_KINDS = {
    "画像": "png jpg jpeg heic heif gif webp tiff tif bmp psd raw cr2 nef dng",
    "PDF": "pdf",
    "Office 文書": "doc docx xls xlsx xlsm ppt pptx pages numbers keynote odt ods odp rtf",
    "アーカイブ": "zip tar gz tgz bz2 xz 7z rar dmg pkg iso jar",
    "音声・動画": "mp3 m4a wav aac flac ogg opus aiff mp4 mov m4v avi mkv webm",
    "データベース": "sqlite sqlite3 db db3 realm mdb accdb",
    "鍵・証明書": "pem p12 pfx key p8 jks keystore cer crt der csr gpg kdbx mobileprovision ovpn",
}
EXT_MAP = {e: k for k, v in EXT_KINDS.items() for e in v.split()}
KEY_NAMES = {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", ".netrc", ".npmrc", ".pypirc", "credentials"}
ENV_OK_SUFFIX = (".example", ".sample", ".template", ".dist")


def file_kind(path, size):
    base = path.rsplit("/", 1)[-1]
    low = base.lower()
    if (low == ".env" or low.startswith(".env.")) and not low.endswith(ENV_OK_SUFFIX):
        return ".env（環境変数・秘密情報）"
    if low in KEY_NAMES:
        return "鍵・認証情報"
    if "." in low:
        kind = EXT_MAP.get(low.rsplit(".", 1)[-1])
        if kind:
            return kind
    if size is not None and size > BIG_FILE:
        return f"大きなファイル（{size / 1048576:.1f}MB > 5MB）"
    return None

# ---------------------------------------------------------------- 各フック

def run_gitleaks(top):
    exe = None
    for d in os.environ.get("PATH", "").split(":") + ["/opt/homebrew/bin", "/usr/local/bin"]:
        c = os.path.join(d, "gitleaks")
        if d and os.access(c, os.X_OK):
            exe = c
            break
    if not exe:
        eprint("leakguard: 警告: gitleaks が見つからないため秘密情報の検査を省略しました（brew install gitleaks）。")
        return True
    r = subprocess.run([exe, "git", "--pre-commit", "--staged", "--redact", "--no-banner",
                        "--no-color", "-v", "--log-level", "warn", top],
                       cwd=top, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode == 0:
        return True
    eprint("leakguard: gitleaks が秘密情報らしき文字列を検出しました（値は伏せています）。")
    eprint(r.stdout.decode("utf-8", "replace").rstrip())
    eprint("  誤検出なら、その行に `gitleaks:allow` を書くか .gitleaksignore に fingerprint を足す（ユーザーの承認を得てから）。")
    return False


def ident_email(var):
    v = git_text("var", var) or ""
    m = re.search(r"<([^>]*)>", v)
    return m.group(1) if m else ""


def pre_commit():
    top = git_text("rev-parse", "--show-toplevel")
    if not top:
        return 0
    os.chdir(top)
    scope = scope_of()
    ok = True

    # 1. 秘密情報（全リポジトリ）
    if not run_gitleaks(top):
        ok = False

    entries = staged_entries()
    sizes = blob_info([sha for st, sha, _ in entries if st in ("A", "C", "M", "R")])

    if scope == "own":
        # 3. 作者・コミッターのメール
        for var, label in (("GIT_AUTHOR_IDENT", "作者"), ("GIT_COMMITTER_IDENT", "コミッター")):
            email = ident_email(var)
            if email.lower() != NOREPLY:
                eprint(f"leakguard: {label}のメールが noreply ではありません。")
                eprint(f"  git config user.email {NOREPLY}  を設定してから commit し直してください。")
                ok = False
                break

        # 2. 個人情報パターン（追加行・新しいファイル名・バイナリの文字列）
        matcher = Matcher(load_patterns())
        hits = []
        for st, sha, path in entries:
            if st in ("A", "C", "R"):
                for k in matcher.kinds(path):
                    hits.append(f"  {path}（ファイル名）  [{k}]")
        bins = binary_paths()
        for path, lineno, text in added_lines():
            for k in matcher.kinds(text):
                hits.append(f"  {path}:{lineno}  [{k}]")
                if len(hits) > MAX_REPORT:
                    break
            if len(hits) > MAX_REPORT:
                break
        for st, sha, path in entries:
            if path in bins and st in ("A", "C", "M", "R"):
                for k in matcher.kinds(blob_text(sha)):
                    hits.append(f"  {path}（バイナリ内の文字列）  [{k}]")
        if hits:
            eprint("leakguard: 個人情報・絶対パスに一致する内容があります（一致した値は伏せています）。")
            for h in hits[:MAX_REPORT]:
                eprint(h)
            if len(hits) > MAX_REPORT:
                eprint("  …（以下省略）")
            eprint("  該当箇所を消すか、相対パス・~・架空の値に置き換えてから commit し直してください。")
            ok = False

    # 4. 意図しない種類のファイル（新しく追加されるものだけ）
    flagged = []
    for st, sha, path in entries:
        if st in ("A", "C"):
            k = file_kind(path, sizes.get(sha))
            if k:
                flagged.append(f"  {path}  [{k}]")
    if flagged:
        allow = os.environ.get("ALLOW_BINARY") == "1"
        if scope == "own" and not allow:
            eprint("leakguard: 画像・文書・アーカイブ・鍵などのファイルが新しく追加されています。")
            for f in flagged:
                eprint(f)
            eprint("  意図した追加なら、中身（個人情報・実データが写っていないか）を確かめたうえで、")
            eprint("  その commit だけ  ALLOW_BINARY=1 git commit ...  で許可できます（ユーザーの承認を得てから）。")
            ok = False
        elif not allow:
            eprint("leakguard: 注意: 画像・文書・鍵などのファイルが新しく追加されています（このリポジトリでは警告のみ）。")
            for f in flagged:
                eprint(f)
    return 0 if ok else 1


def commit_msg(path):
    if scope_of() != "own":
        return 0
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return 0
    cc = git_text("config", "--get", "core.commentChar") or "#"
    if cc in ("auto", ""):
        cc = "#"
    matcher = Matcher(load_patterns())
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.startswith(cc) and ">8" in line and "---" in line:
            break  # commit -v の差分部分
        if line.startswith(cc):
            continue
        for k in matcher.kinds(line):
            hits.append(f"  コミットメッセージ {i} 行目  [{k}]")
    if hits:
        eprint("leakguard: コミットメッセージに個人情報・絶対パスに一致する内容があります（値は伏せています）。")
        for h in hits:
            eprint(h)
        return 1
    return 0


def pre_push(remote, url):
    if scope_of(url=url or "", use_origin=False) != "own":
        return 0
    data = sys.stdin.read()
    bad = []
    matcher = Matcher(load_patterns())
    zero = re.compile(r"^0+$")
    for line in data.splitlines():
        p = line.split()
        if len(p) != 4 or zero.match(p[1]):
            continue
        local_sha, remote_sha = p[1], p[3]
        rng = [local_sha, "--not", "--remotes"]
        if not zero.match(remote_sha):
            rc, _ = git("cat-file", "-e", remote_sha)
            if rc == 0:
                rng = [f"{remote_sha}..{local_sha}"]
        # 他人（upstream の作者・dependabot 等）の commit は止めない。
        # 止めるのは、作者・コミッターの名前やメールに本人の個人情報が入った commit だけ。
        rc, out = git("log", "--format=%h%x00%an <%ae>%x00%cn <%ce>", *rng)
        for l in out.decode("utf-8", "replace").splitlines():
            h, a, c = (l.split("\x00") + ["", ""])[:3]
            if matcher.kinds(a) or matcher.kinds(c):
                bad.append(h)
    if bad:
        eprint("leakguard: 作者・コミッター欄に個人情報（実名・個人のメール）が入った commit を ikotera/* へ push しようとしています。")
        eprint("  対象: " + " ".join(bad[:20]) + (" …" if len(bad) > 20 else ""))
        eprint(f"  git config user.name ikotera と user.email {NOREPLY} にして作り直してください（push 済みの履歴は書き換えない）。")
        return 1
    return 0


def main(argv):
    if len(argv) < 2:
        return 0
    cmd = argv[1]
    # 公開しない非公開リポジトリは `git config leakguard.scope off` で検査を全部外す
    # （リポジトリ固有のフックへの中継は dispatch.sh が続ける）。公開する前に必ず外すこと。
    if git_text("config", "--get", "leakguard.scope") == "off":
        return 0
    if cmd == "pre-commit":
        return pre_commit()
    if cmd == "commit-msg" and len(argv) >= 3:
        return commit_msg(argv[2])
    if cmd == "pre-push":
        return pre_push(argv[2] if len(argv) > 2 else "", argv[3] if len(argv) > 3 else "")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

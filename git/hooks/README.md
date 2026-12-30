# 共通 Git フック（leakguard）

全リポジトリ共通の Git フック。個人情報・秘密情報・意図しないファイルが commit されて公開されるのを防ぐ。`git/install.sh` が `git config --global core.hooksPath` をこのフォルダに設定する（既に別の値があれば上書きしない）。

## 構成

| ファイル | 役割 |
|---|---|
| `pre-commit`・`commit-msg`・`pre-push` ほか | 各フック名の入口。`lib/dispatch.sh <フック名>` へ渡すだけ |
| `lib/dispatch.sh` | 検査を呼び、リポジトリ固有のフックへ中継する（POSIX sh） |
| `lib/leakguard.py` | 検査の本体（`/usr/bin/env python3 -I`、標準ライブラリだけ） |
| 各リポジトリの `scripts/check_registry`（任意） | 正本の一覧（管理表など）と文書の食い違いの検査。`dispatch.sh` が pre-commit で `--staged` を付けて呼ぶ |

`core.hooksPath` をグローバルに設定すると、各リポジトリの `.git/hooks/` は Git から直接は呼ばれなくなる。そのため入口は、リポジトリ固有のフック（`$(git rev-parse --git-common-dir)/hooks/<フック名>`）が実行可能なら、引数・標準入力ごと中継する（検査が通ったあとに呼び、その終了コードを返す）。`reference-transaction`・`post-index-change`（頻繁に呼ばれて遅くなる）、`push-to-checkout`（置くだけで既定の動作が変わる）、`proc-receive`・`fsmonitor-watchman` は入口を置かず中継しない。リポジトリ側で `core.hooksPath` を設定するツール（husky 等）はこの共通フックより優先されるので、その場合は共通の検査が走らない。

## 検査の内容

対象はステージされた内容のうち「追加される行」と「新しく追加されるファイル」だけ（既存の内容は見ない）。

| 検査 | ikotera/* と origin なしのリポジトリ | それ以外（業務・他人のリポジトリ） |
|---|---|---|
| 1. gitleaks（`gitleaks git --pre-commit --staged --redact`）。リポジトリの `.gitleaks.toml`・`.gitleaksignore`・`gitleaks:allow` を尊重。gitleaks が無ければ警告して続行 | 拒否 | 拒否 |
| 2. 個人情報・絶対パス（追加行・新しいファイル名・バイナリ内の文字列） | 拒否 | 検査しない（実名が正当に現れるため） |
| 3. 作者・コミッターのメールが `12778786+ikotera@users.noreply.github.com` か | 拒否 | 検査しない |
| 4. 新しく追加される画像・PDF・Office 文書・アーカイブ・音声動画・DB・5MB 超・`.env`・鍵・証明書 | 拒否（`ALLOW_BINARY=1` で許可） | 警告のみ |
| commit-msg: メッセージの個人情報・絶対パス | 拒否 | 検査しない |
| pre-push: push する commit の作者・コミッター欄に本人の実名・個人のメールが入っていないか（push 先 URL が ikotera/* のとき。upstream の作者や dependabot など他人の commit は止めない） | 拒否 | 検査しない |

検出パターンの値は**このリポジトリに書かない**（公開なので、書くとそれ自体が流出になる）。フックが実行時に次から作る。

- `$HOME`（実行時のホームディレクトリの絶対パス）
- `~/.config/personal/leak-patterns.txt`（非公開、権限 600）。1行1パターンの部分一致（大文字小文字を区別しない）。先頭が `re:` の行は正規表現、`#` で始まる行はコメント
- `~/.config/personal/profile.md`（フォーム入力用の個人情報）の `- 項目: 値` のうち、氏名（漢字・カナ・ローマ字と姓名を続けた形）・メール・電話・郵便番号・生年月日・住所の番地以降・勤務先・口座番号・口座名義。短い値（数字は6桁未満、英字は4文字未満、ほかは3文字未満）と、都道府県・市区郡・性別などの一般的な項目は誤検出を避けて使わない。英数字の値は単語の境界でだけ一致させるので、公開してよいハンドル名 `ikotera`・`com.ikotera.*` は止まらない

拒否メッセージには、ファイル名・行番号・パターンの種類（例: `leak-patterns.txt の 3 行目`、`profile.md の住所`）だけを出し、一致した値は伏せる。

## 一覧の照合（scripts/check_registry）

PLAN.md の外に正本の一覧（Excel の管理表・台帳など）を持つプロジェクトで、登録漏れを commit の時に止める。規約は `shared-references/dev/workflow.md` の「PLAN の外にある一覧」。

- 呼ぶ条件: origin が `github.com/ikotera/*` で、`scripts/check_registry` が実行可能で、Git に入っている（追跡されている）こと。他人のリポジトリのスクリプトは実行しない。`leakguard.scope off` のリポジトリでも呼ぶ
- 呼び方: `scripts/check_registry --staged`。0 以外で終わると commit を止める。引数なしは全体の照合で、`scripts/bump_version.sh` と単体テストから呼ぶ
- `--staged` は、ステージした追加行と一覧だけを見る（別のセッションが作業中の内容で止めない）。関係するファイルが無い commit（自動の記録など）では何もせず 0 で終わる。標準ライブラリだけで書き、1秒以内に終える
- 名前の食い違いのほか、記入ルール（選択肢・字数・空欄）の違反と、リンク先の有無も見る
- 止まったら一覧に登録して、同じ commit に入れる。例: `ikotera/edge-lab`

## 止まったとき

**原因を直すのが原則。** 該当箇所を消すか、相対パス・`~`・架空の値に置き換えて commit し直す。

意図した追加で例外にする方法（いずれも**ユーザーの承認を得てから**使う。エージェントが自分の判断で使わない）:

- 画像などの追加: 中身に個人情報・実データが写っていないかを確かめ、その commit だけ `ALLOW_BINARY=1 git commit ...`。個人情報・秘密情報の検査はこの場合も行う
- gitleaks の誤検出: その行に `gitleaks:allow` を書くか、`.gitleaksignore` に表示された Fingerprint を足す
- 公開しない非公開リポジトリ（knowledge-base・career・personal-assistant など）: `git config --local leakguard.scope off` で検査を全部外す（リポジトリ固有のフックへの中継は続く）。利用者の方針で、非公開リポジトリは検査しない。新しく非公開リポジトリを作ったときも同じ設定にする。公開に切り替える前には必ず `git config --local --unset leakguard.scope` で外す。
- 秘密情報（gitleaks）の検査だけ残したい場合: `git config --local leakguard.scope other` でそのリポジトリを「それ以外」の扱いにする（`own` にすると、origin が他人でも厳しく検査する）

`git commit --no-verify`（`-n`）や `git push --no-verify` は、すべての検査とリポジトリ固有のフックを飛ばす。**エージェントは使わない**。ユーザーが明示的に指示したときだけ使う。

## 所要時間

普通の commit で 0.4 秒前後（大半は gitleaks）。約1万行の `Cargo.lock` の追加で 0.7 秒。乱数のような高エントロピーの行が数万行あると gitleaks が10秒以上かかる。

## 試し方

使い捨てのリポジトリを作って `git commit` してみる。値を画面に出さずに確かめるには、拒否メッセージの「種類」だけを見る。

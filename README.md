# dotfiles

Claude Code / Codex CLI / Gemini CLI / Hermes Agent 間で共有する AI エージェント設定（指示書・skills・フック等）の正本。
各マシンの設定ファイルからシンボリックリンクで参照し、Claude Code のクラウドセッションには環境設定のセットアップスクリプトで配信する。

**このリポジトリは公開**。秘密情報（トークン・鍵・個人情報）を置かないこと。自動同期（`bin/sync.sh`）はトークン様の文字列を検知するとコミットを中止する。共通の Git フック（`git/hooks/`）も、個人情報・絶対パス・秘密情報・画像などの追加を commit 時に止める。

## ディレクトリ構成

```text
dotfiles/
  CLAUDE.md                 # Claude Code 用エントリ。@instructions/shared-instructions.md を import（RTKは含めない）
  AGENTS.md                 # Codex CLI 用エントリ。shared-instructions.md に加え @~/.codex/RTK.md も import
  instructions/
    shared-instructions.md  # 全ツール共通の出力整形・回答規約（正本）
    gemini-instructions.md  # Gemini CLI 固有の規約
    hermes-instructions.md  # Hermes 固有の差分（dotfiles-bridge プラグインが shared-instructions.md と一緒に注入）
  skills/<skill-name>/      # Claude Code の Skill（references/ は shared-references/ への相対 symlink。クラウドでは実体化してコピー）
  shared-references/        # skills から共有参照される規約・テンプレート類の正本
    dev/                    # アプリ開発の規約（原則・ワークフロー・版・技術選定・macOS の見た目）とテンプレート
  adapters/claude/stop_hook.py   # Stop フック用アダプタ（policy/check_formatting.py を橋渡し）
  adapters/hermes/               # Hermes 専用の設定（プラグイン・SOUL.md・Hermes 専用スキル・setup.sh）。詳細は adapters/hermes/README.md
  policy/check_formatting.py     # 出力整形ルールの検査本体（ベンダ非依存）
  bin/
    sync.sh                 # ローカル(macOS)の自動同期
    build-queue             # 手元で例外的に重いビルドをするときの順番待ち（原則は Actions でビルドする）（~/.local/bin/cargo と ~/.local/bin/build-queue から symlink）
    cloud_setup.sh          # クラウド環境: ~/.claude へ CLAUDE.md・instructions をリンクし、skill を実体化してコピー
    verify_cloud_setup.sh   # クラウドセッションでの動作確認
  zsh/.zshrc                # zsh 設定の正本（~/.zshrc から symlink。秘密は ~/.zshrc.local へ）
  zsh/.zshenv               # 全ての zsh で読む設定の正本（~/.zshenv から symlink。~/.local/bin を ~/.cargo/bin より前に置く）
  git/hooks/                # 全リポジトリ共通の Git フック（個人情報・秘密情報・意図しないファイルの流出防止）。詳細は git/hooks/README.md
  git/install.sh            # git config --global core.hooksPath を git/hooks に設定（何度実行してもよい）
  cargo/config.toml         # ~/.cargo/config.toml の正本（中間成果物を ~/.cargo/build.noindex に集約）
  storage/storage-maintenance.sh  # 内蔵SSDの自動整理と容量レポート（launchd で1時間ごと）
  storage/com.ikotera.storage-maintenance.plist  # 上の launchd 設定の正本（~/Library/LaunchAgents へコピー）
  storage/spotlight-monitor.sh    # CoreSpotlight の Journals 肥大を手動で確認（要フルディスクアクセス）
```

## アプリ開発の標準手順（shared-references/dev/）

file-classifier（Rust＋GPUI 製のファイラー）の進め方を一般化した、AI エージェント共通の開発手順。Claude Code では skill `plan-driven-dev` から、Codex・Gemini では `instructions/` の規約から参照する。

| ファイル | 内容 |
|---|---|
| `principles.md` | 省資源・心地よさ・堅牢性・技術選定・見た目（GUI は常に英語）・版・知識の循環の原則と、それぞれの確かめ方 |
| `workflow.md` | 立ち上げ、1回分の開発（要望 → ステップ → 実装 → 確認 → 版 → push → 入れ替え → 報告）、knowledge-base の使い方、distill の時機 |
| `versioning.md` | ステップ単位の SemVer、メイン画面への版の表示、`bump_version.sh` |
| `stack-selection.md` | Rust コア＋フロントエンド（SwiftUI・GPUI・Tauri 等）の選び方、ワークスペースの決まりごと |
| `macos-look-and-feel.md` | 参照アプリ（Finder 等）に合わせるためのチェック項目 |
| `public-repo-and-ci.md` | 公開リポジトリの安全策（三層）、非公開から公開への切り替え手順、GitHub Actions でのビルド・成果物の入れ替え・公開リポジトリでの安全な書き方 |
| `templates/` | `PLAN.md`・`WISHLIST.md`・`AGENTS.md`・`CLAUDE.md`・`Cargo.toml`・`gitignore`（直下だけ許可制）・`LICENSE-MIT`・`LICENSE-APACHE`・`build-macos.yml`（Actions の雛形）・`scripts/`（`bump_version.sh`・`bundle.sh`・`make_icon.swift`） |

## CLAUDE.md と AGENTS.md の関係

- Claude Code は `CLAUDE.md`、Codex CLI は `AGENTS.md` というファイル名を読む。規約の実体は `instructions/shared-instructions.md` に一本化している。
- `CLAUDE.md` は `@instructions/shared-instructions.md` という**相対パス**の `@import` を持つ。`@import` の相対パスは「importする側のファイルが読まれた見かけ上のパス」を基準に解決されるため、`~/.claude/CLAUDE.md` から読まれる場合に備えて `~/.claude/instructions` を `instructions/` へのsymlinkにしている。
- Hermes は `@import` を解決せず、`~/.claude/CLAUDE.md`・`~/.codex/AGENTS.md` も読まない。代わりに `adapters/hermes/plugin`（dotfiles-bridge）が、新しいセッションごとに `instructions/shared-instructions.md` と `instructions/hermes-instructions.md` をファイルから読んでシステムプロンプトに入れる（中身のコピーは持たない）。
- **RTK**（[rtk-ai/rtk](https://github.com/rtk-ai/rtk)、bashコマンド出力を圧縮してトークンを節約するCLIプロキシ）はローカルにしかインストールされていない。共有ファイル（`CLAUDE.md`・`shared-instructions.md`）にRTKの `@import` を置くと、クラウドセッションが存在しないファイルを探して無駄な呼び出しをするため、RTKの読み込みはローカルの `~/.claude/CLAUDE.md`（git管理外の実ファイル）に限定している。

## ローカル（macOS）のセットアップ

```bash
git clone https://github.com/ikotera/dotfiles.git ~/Github/dotfiles
mkdir -p ~/.agents/skills   # 実フォルダ（dotfiles への symlink にしない）
for s in ~/Github/dotfiles/skills/*/; do ln -sfn "${s%/}" ~/.agents/skills/"$(basename "$s")"; done
mkdir -p ~/.claude/skills
for s in ~/Github/dotfiles/skills/*/; do ln -sfn "${s%/}" ~/.claude/skills/"$(basename "$s")"; done
ln -sfn ~/Github/dotfiles/instructions ~/.claude/instructions
ln -sfn ~/Github/dotfiles/AGENTS.md ~/.codex/AGENTS.md
ln -sfn ~/Github/dotfiles/instructions ~/.codex/instructions
ln -sfn ~/Github/dotfiles/zsh/.zshrc ~/.zshrc
ln -sfn ~/Github/dotfiles/zsh/.zshenv ~/.zshenv
ln -sfn ~/Github/dotfiles/cargo/config.toml ~/.cargo/config.toml
bash ~/Github/dotfiles/git/install.sh   # 共通の Git フック（core.hooksPath。既に別の値があれば上書きしない）
ln -sfn ~/Github/dotfiles/bin/build-queue ~/.local/bin/build-queue   # ビルドの順番待ち
ln -sfn ~/Github/dotfiles/bin/build-queue ~/.local/bin/cargo         # cargo の重いサブコマンドを自動で順番待ちにする
ln -sfn ~/Github/dotfiles/bin/agent-reach-patch.py ~/.local/bin/agent-reach-patch   # Agent Reach を使う場合
bash ~/Github/dotfiles/adapters/hermes/setup.sh   # Hermes を使う場合（何度実行してもよい）
```

内蔵SSDの自動整理（`storage/storage-maintenance.sh`）は launchd から1時間ごとに起動する（`cp storage/com.ikotera.storage-maintenance.plist ~/Library/LaunchAgents/ && launchctl bootout gui/$(id -u)/com.ikotera.storage-maintenance; launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.ikotera.storage-maintenance.plist`）。消すのは再ビルドで戻るものだけ。毎回、空きが40GB未満なら cargo build-dir を古い順に空き80GBまで消す（30分以内に使ったものは残す）。1日1回（cargo・rustc が動いていないとき）、14日未使用か20GB超の build-dir、使い捨てフォルダ（Hermes の scratch・TMPDIR）由来で2日未使用の build-dir、30日未使用の `target` を消す。ログは `~/Library/Logs/storage-maintenance/storage.log`、空きが40GB未満なら通知する。

macOS 27.0 以降、`~/Library/Metadata/CoreSpotlight/DocumentProcessing/PipelineStorage/Embedding/Journals` が処理されずに毎日 100MB 前後ずつ増える。月1回程度 `storage/spotlight-monitor.sh` を手動で実行して容量・日別増加・目安（15GB）への到達予測を確認し、履歴は `~/Library/Logs/storage-maintenance/spotlight-history.csv` に残る。目安を超えたら CoreSpotlight のリセットを検討する。

ビルドの順番待ち（`bin/build-queue`）は、複数のエージェントが別々のプロジェクトで同時にビルドして Mac 全体が応答しなくなるのを防ぐ（2026-12-09、Rust のビルド2本が重なって load average が 30 を超え、Hermes の gateway につながらなくなった）。`~/.local/bin/cargo` をこのスクリプトへの symlink にしてあり、`build`・`test`・`check`・`clippy`・`run` 等の重いサブコマンドだけを macOS 標準の `lockf` で1本ずつに並べ、`taskpolicy -c utility` で優先度を下げて本物の `~/.cargo/bin/cargo` を実行する（`fmt`・`metadata`・`--version` 等は素通し）。ロックはプロセスが終わればカーネルが外すので、残骸は残らない。cargo 以外は `build-queue run <コマンド>`、状況は `build-queue status`。`BUILD_QUEUE=0` で素通し、`BUILD_QUEUE_TIMEOUT`（既定 3600 秒）で待つ上限、`BUILD_QUEUE_QOS`（既定 `utility`。`background` は高効率コアだけを使う）で優先度を変えられる。PATH を引き継がずに起動した bash（`env -i bash -c` 等）は `~/.cargo/bin/cargo` を直接拾うため、順番待ちにならない。

API キー等の秘密やマシン固有の設定は、git 管理外の `~/.zshrc.local`（`chmod 600`）に書く。`~/.zshrc` の末尾で存在すれば読み込まれる。

`~/.claude/skills` はディレクトリごとリンクせず、実ディレクトリの中に skill を1件ずつリンクする。Claude デスクトップアプリが `~/.claude/skills/synced/` に Anthropic 製 skill（著作権表示つき・再配布不可）を同期するため、ディレクトリごとリンクするとそれがこのリポジトリに入り、自動同期で公開されてしまう（2026-09〜10 に実際に起きた）。念のため `.gitignore` にも `skills/synced/` を入れてある。

`~/.agents` も同じ理由で実フォルダにし、`~/.agents/skills` に自作の skill を1件ずつリンクする。`~/.agents/skills` は複数のエージェントが共有する置き場所で、Codex が直接読み、`npx skills add -g` や `agent-reach setup` は第三者の skill の実体と `~/.agents/.skill-lock.json` をここへ書き込む。`~/.agents` を dotfiles への symlink にすると、それらがこのリポジトリに入って公開され（2026-11 に実際に起きた）、symlink をたどる書き込みを拒むツール（Agent Reach）は動かない。第三者の skill は git 管理外なので、別の Mac では `npx skills add -g <source>`（source は `~/.agents/.skill-lock.json` の `source`）や各ツールの手順で入れ直す。

Agent Reach には手元の改変を当てている（`bin/agent-reach-patch.py`、`~/.local/bin/agent-reach-patch` へ symlink）。YouTube の字幕を元の言語の1本だけ取りに行くようにし（上流は自動翻訳の字幕まで取りに行き HTTP 429 になりやすい）、429 のあとの停止を 3600 秒から 600 秒にする。`agent-reach update` で元に戻るので、更新は `agent-reach-patch --update` で行う。Hermes の cron `third-party-update`（毎週月曜8時、`adapters/hermes/scripts/third-party-update.sh`）が、Agent Reach と `npx skills` で入れたスキルの更新を確かめて自動で入れ、改変も当て直す。変化か失敗があったときだけ報告する。

`~/.claude/CLAUDE.md` は symlink ではなく実ファイルにする（`rtk` 未導入なら1行目のみでよい）。

```bash
cat > ~/.claude/CLAUDE.md <<'EOF'
@~/Github/dotfiles/CLAUDE.md

@~/.claude/RTK.md
EOF
```

コミットの作者メールを公開しないため、このリポジトリのコミットはGitHubの noreply アドレスを使う（リポジトリ内のgit設定で指定済み）。

## クラウドセッションへの配信

クラウド環境（Claude Code on the web）の**環境設定のセットアップスクリプト**に次を設定する。ここで `~/.claude/` を用意するので、どのリポジトリに紐づくセッションでも効く。

```bash
#!/bin/bash
# rev: 2
rm -rf "$HOME/dotfiles"
git clone --quiet --depth 1 https://github.com/ikotera/dotfiles.git "$HOME/dotfiles" \
  && bash "$HOME/dotfiles/bin/cloud_setup.sh" \
  || echo "dotfiles setup failed" >&2
```

- 失敗してもセッションの起動を止めないよう `||` で握りつぶす。失敗に気づけるよう `bin/verify_cloud_setup.sh` で確認する。
- 実際のクラウドセッションで、次の3点を確認済み（2026-09-20）。
  - ユーザー全体の `~/.claude/CLAUDE.md` が、別リポジトリのセッションでも読み込まれる。
  - セットアップスクリプトは `CLAUDE.md` の読み込みより前に完了し、`@import` も解決される。
  - skills は `~/.claude/skills/<名前>` に1件ずつ置けば自動検出される（`~/.claude/skills/` には標準skillが入っているので、ディレクトリごと置き換えない）。
- **クラウドでは skill を symlink ではなく、`cp -RL` で実体化したコピーとして置く**（2026-10-13 に変更）。symlink のままだと `references/vocabulary.md` 等が読めなかった。`references/` 内のファイルは `../../../shared-references/...` への相対 symlink で、カーネルは `~/dotfiles/skills/<名前>/references/` 基準で正しく解決するが、ツールがこれを見かけ上のパス `~/.claude/skills/<名前>/references/` 基準で文字列として解決すると `~/.claude/shared-references/`（存在しない）を指す。また作業ディレクトリ外の `~/dotfiles` が読み取りの許可範囲外になる可能性もある。コピーにすれば規約ファイルが skill のディレクトリ内の実ファイルになり、どちらの場合も読める。環境は `rev` ごとに作り直されるので、コピーでも古くなる心配は symlink と変わらない。
- **環境はキャッシュされ、セッションごとにはスクリプトが再実行されない。** dotfilesを更新したら、スクリプトの `# rev: N` を上げて（内容を変えて）環境を再構築させる。`# rev` のコメント行だけを書き換えても再構築されることを確認済み（2026-10-13）。キャッシュは少なくとも1時間保持され、有効期限そのものは未確認。

### 動作確認

クラウドセッションで次を実行する（`~/dotfiles` はcloneした場所。どのリポジトリのセッションでもよい）。

```bash
bash ~/dotfiles/bin/verify_cloud_setup.sh
```

`~/.claude` 配下のリンク、skillの認識（実体のコピーで symlink が残っていないか、references が dotfiles と一致するか）、RTK参照の混入、dotfilesの鮮度（リモートより古ければ警告）を確認し、問題があれば `NG` を表示して `exit 1` になる。

## 自動同期（macOS）

`bin/sync.sh` が `git pull --rebase --autostash` → 変更があればコミット（トークン様の文字列があれば中止）→ `git push` を行う。launchd の LaunchAgent `com.ikotera.dotfiles-sync`（`~/Library/LaunchAgents/com.ikotera.dotfiles-sync.plist`）から30分ごとに実行される。ログは `~/Library/Logs/dotfiles-sync/sync.log`。

launchd は最小限の `PATH` しか渡さず、`git` が Xcode Command Line Tools のスタブに解決されてライセンス未同意エラーになるため、`sync.sh` 冒頭で `/opt/homebrew/bin` を `PATH` に追加している。

```bash
launchctl print gui/$(id -u)/com.ikotera.dotfiles-sync      # 状態確認
launchctl kickstart -k gui/$(id -u)/com.ikotera.dotfiles-sync   # 即時実行
launchctl bootout gui/$(id -u)/com.ikotera.dotfiles-sync    # 無効化
```

Linux / Windows では同等のスケジューラ（cron・systemd timer・タスクスケジューラ）から `bin/sync.sh` を呼び出す仕組みを別途用意する（Windows は移植版が必要）。

## 経緯

`ikotera/agents`（旧）→ private の `ikotera/dotfiles` → `ikotera/knowledge-base` 内の `dotfiles/` へ統合、を経て、現在の公開リポジトリになった。クラウド環境ではセッションに紐づいたリポジトリ以外のprivateリポジトリへgitアクセスできず（PATを設定しても不可）、submodule・起動時cloneのいずれも成立しなかったため。公開リポジトリなら認証なしでcloneできることをクラウドセッションで確認し、この構成に落ち着いた。旧リポジトリの履歴は非公開のアーカイブ（`ikotera/dotfiles-archive`）に残している。

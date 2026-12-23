# 公開リポジトリの安全策と GitHub Actions でのビルド

自作アプリを公開リポジトリにし、重いビルドを GitHub Actions に任せるための手順。背景: Mac で Rust をビルドすると負荷でシステムが不安定になる（GPUI 等のリリースビルドは 10〜40 分かかる）。そのためローカルで負荷の大きいビルドは**公開・非公開を問わず原則行わず**、Actions で行う。公開リポジトリなら標準ランナーが無料。個人情報が多いリポジトリ（personal-assistant 等）は非公開のままにする。

## 1. 公開リポジトリの安全策（三層）

公開した内容は誰でも読め、履歴からも消せない（フォーク・クローンに残る）。したがって「公開してから直す」は効きにくく、**commit の前に止める**層を重ねる。

| 層 | 何をするか | 限界 |
|---|---|---|
| 1. 共通フック leakguard（`git/hooks/`、[README](../../git/hooks/README.md)） | commit・push の前に、gitleaks・個人情報・絶対パス・作者メール・画像や鍵などの意図しないファイルを検査して止める | 手元のフックなので、`--no-verify`・フックの無い環境（クラウド・Web の編集）・`core.hooksPath` を上書きするツールでは働かない。検出パターンは利用者の非公開ファイルにあるので、載っていない種類の個人情報は検出できない |
| 2. 直下許可制の `.gitignore`（`templates/gitignore`）と `.private/` | リポジトリ直下は許可した名前だけを追跡する。画面キャプチャ・確認用の画面写真・実データ・作業メモは直下の `.private/`（無視される）に置く。画像はビルド・動作に必要なものだけを commit する（`workflow.md`） | 直下だけの仕組みで、許可したサブフォルダの中は守らない。`git add -f` で破れる |
| 3. GitHub のシークレットスキャンと push 保護 | 既知の形式のトークン・鍵を含む push をサーバー側で拒否・通知する | 秘密情報の「形式」だけが対象で、実名・住所・実データは見ない。非公開リポジトリでは Free プランで使えない（公開にしてから有効化する） |

どれも単独では不十分。個人情報の流出は 1 と 2 で、秘密情報の流出は 1 と 3 で重ねて防ぐ。フックが止めたら、原因を直す（`--no-verify`・`ALLOW_BINARY=1` は利用者の承認なしに使わない）。

## 2. 非公開リポジトリを公開に切り替える手順

`<repo>` はリポジトリ名、`<個人のメール>` 等は実際の値に置き換える（この文書や commit に実値を書かない）。

0. **検査を戻す**: 非公開のあいだは `leakguard.scope off` で共通フックの検査を外しているので、`git config --local --unset leakguard.scope` で戻す。以降の commit は厳しい検査を通る。
1. **作業を止め、バックアップを取る**（履歴を書き換えるので、戻せるようにする）。

   ```sh
   cd ~/Github/<repo>
   tar -czf ~/<repo>-backup.tar.gz -C .. <repo>
   git bundle create ~/<repo>-backup.bundle --all
   ```

2. **gitleaks で全履歴を走査する**。

   ```sh
   gitleaks git --redact -v .
   ```

   見つかった秘密情報は、履歴を直す前にまず失効させる（履歴から消しても、一度でも公開した値は漏れたものとして扱う）。

3. **個人情報を洗い出す**。実名・個人のメール・`/Users/<名前>` の絶対パス・取引先や実在の人名・実データ（メール・ログ・それらの画面写真）・バンドル ID への実名を、全履歴から探す。パターンは `~/.config/personal/leak-patterns.txt` と `profile.md` にあるので、値を画面や文書に出さずに件数と場所だけを確かめる。

   ```sh
   git log --all --format='%an <%ae>%n%cn <%ce>' | sort -u          # 作者・コミッター（実メールがないか）
   git rev-list --all | xargs -n1 git ls-tree -r --name-only | sort -u | grep -iE '\.(png|jpe?g|pdf|docx?|xlsx?|zip|sqlite|db|env|pem|key)$'   # 画像・文書・鍵などの混入
   git grep -n -i -f ~/.config/personal/leak-patterns.txt $(git rev-list --all) | cut -d: -f1-3   # 値は出さず場所だけ
   ```

4. **`git filter-repo` で履歴を書き換える**。`mailmap` で作者を noreply に統一し、`replace-text` で絶対パス・実名を置換する。画像など丸ごと消すものは `--path <ファイル> --invert-paths`。ビルド・動作に不要な画像（`docs/` の確認用の画面写真など）は、先に `.private/` へ移してから履歴からも消す。

   ```sh
   # mailmap.txt（1行）: ikotera <12778786+ikotera@users.noreply.github.com> <古い個人のメール>
   # replace.txt（1行1件）: <置換前の文字列>==><置換後。例: ~ や <name> のような架空・相対の値>
   git filter-repo --mailmap mailmap.txt --replace-text replace.txt
   ```

   mailmap・replace のファイルは実値を含むので、リポジトリの外に置き、使い終わったら消す。`git filter-repo` は `origin` を外すので、次の手順の前に付け直す。

5. **再スキャンする**: 手順 2・3 をもう一度行い、検出が 0 件であることを確かめる。

6. **強制 push する（まだ非公開のまま）**。履歴を書き換えたこのリポジトリだけの例外。他のリポジトリや公開済みのリポジトリでは強制 push しない。

   ```sh
   git remote add origin git@github.com:ikotera/<repo>.git
   git push --force --all origin && git push --force --tags origin
   ```

7. **LICENSE を置く**: `LICENSE-MIT`・`LICENSE-APACHE`（`Cargo.toml` の `license = "MIT OR Apache-2.0"`、`Copyright (c) <年> ikotera`）。第三者由来のコード・アセットは `THIRD_PARTY_NOTICES.md` に出典とライセンスを書く。`.gitignore` の直下許可に `THIRD_PARTY_NOTICES.md` が入っていることを確かめる。

8. **バンドル ID に実名を使っていないか確かめ、使っていれば先に変える**（`com.ikotera.<名前>` にする）。変えると macOS は別アプリとして扱うため、権限（TCC）・設定（NSUserDefaults）・ログイン項目が引き継がれない。

   ```sh
   defaults export <旧バンドルID> - > ~/<名前>-prefs.plist      # 旧の設定を退避
   defaults import <新バンドルID> ~/<名前>-prefs.plist           # 新へ取り込む
   tccutil reset All <旧バンドルID>                              # 旧の権限を掃除（新は初回起動で許可し直す）
   ```

   ログイン項目は新しいアプリで登録し直す。

9. **公開に切り替える**（利用者の承認を得てから。取り消せない操作）。

   ```sh
   gh repo edit ikotera/<repo> --visibility public --accept-visibility-change-consequences
   ```

10. **シークレットスキャンと push 保護を有効にする**（公開後でないと Free プランでは使えない）。

    ```sh
    gh api -X PATCH repos/ikotera/<repo> --input - <<'JSON'
    {"security_and_analysis":{"secret_scanning":{"status":"enabled"},"secret_scanning_push_protection":{"status":"enabled"}}}
    JSON
    ```

11. **Actions の設定を確かめる**（§3.5 の「リポジトリ設定」）。

公開済みの履歴は、書き換えてもフォーク・クローン・キャッシュに残る。漏れたと分かったら、秘密情報は失効させ、`git filter-repo` での削除は「完全には消えない」と理解したうえで行う。

## 3. GitHub Actions でビルドする方針

### 3.1 いつ Actions を使うか

| 作業 | 場所 |
|---|---|
| リリースビルド（`cargo build --release`）、`.app` の組み立て、全体テスト（`cargo test --workspace`） | **Actions** |
| 利用者に試してもらうテスト用のビルド（`.app` の zip） | **Actions**（§3.7） |
| 手元での軽い確認（対象クレートの `cargo check -p`・`cargo test -p`・単体テスト1本） | 手元。`cargo` ラッパーまたは `build-queue run` で順番に走らせる（例外的に手元でビルドするときの規定でもある） |

手元の Mac でリリースビルド・依存の多いクリーンビルド・全体試験を走らせない。コストの計測（S0）など、手元で測る必要があるときは利用者の了承を得る。

### 3.2 無料枠の前提（2026-12-11 時点。料金は変わりうるので要確認）

- 公開リポジトリの標準ランナーは無料・無制限。非公開は月 2,000 分の無料枠で、macOS ランナーは分数が10倍消費される。そのため、重いビルドが要る自作アプリは公開を勧める（それ以外のリポジトリは非公開が既定）。個人情報の多い非公開リポジトリでも、ビルドを手元へ戻さず、Actions を必要なときだけ手動で起動する（`workflow_dispatch`）。macOS ランナーの消費が無料枠を超えそうなときや、手元でビルドする例外が要るときは、利用者に確認する。
- 現行の料金・倍率は <https://docs.github.com/billing/managing-billing-for-github-actions/about-billing-for-github-actions> で確かめる。

### 3.3 ワークフローの基本

雛形は [`templates/build-macos.yml`](templates/build-macos.yml)（`.github/workflows/build-macos.yml` に置く）。

- ランナーは `macos-latest`（Apple Silicon、arm64）。Intel 向けが要るときだけ別ジョブを足す。
- トリガーは `workflow_dispatch`（手動）、main への push（ドキュメントだけの変更は `paths-ignore` で除外）、タグ `v*`。
- Rust は `dtolnay/rust-toolchain@stable`、キャッシュは `Swatinem/rust-cache@v2`。`--locked` で `Cargo.lock` どおりにビルドする。
- パッケージングはプロジェクトのスクリプト（`scripts/bundle.sh`）を呼ぶ。無ければバイナリを tar.gz にする。upload-artifact は実行権限を保持しないので、`.app` は `ditto -c -k` で zip にしてから上げる。
- 成果物は `actions/upload-artifact`、`retention-days: 7`（公開リポジトリでは成果物も誰でもダウンロードできるので短くする）。
- action の確認済みの最新メジャー版（2026-12-11、`gh api repos/<owner>/<repo>/releases/latest`）: `actions/checkout` v7（v7.0.1）、`actions/upload-artifact` v7（v7.0.2）、`Swatinem/rust-cache` v2（v2.9.3）、`dtolnay/rust-toolchain` はタグ運用が特殊で、`@stable` などのブランチで版を選ぶ（latest は v1）。Node の版などで古い版が非推奨になるので、年に1回は更新を確かめる。

### 3.4 成果物の取得と入れ替え

```sh
gh workflow run build-macos.yml -R ikotera/<repo>        # 手動で起動（push で起動済みなら不要）
gh run watch -R ikotera/<repo> --exit-status              # 最新の実行の完了を待つ。最新でなければ gh run list で ID を選ぶ
mkdir -p ~/.hermes/cache/scratch/dl && gh run download <run-id> -R ikotera/<repo> -D ~/.hermes/cache/scratch/dl
ditto -x -k ~/.hermes/cache/scratch/dl/*/<アプリ名>.app.zip ~/.hermes/cache/scratch/dl/unpacked
```

入れ替え:

1. 動いていれば終了させる（`osascript -e 'quit app "<アプリ名>"'`）。
2. 古い版を置き換える: `rm -rf "/Applications/<アプリ名>.app" && ditto <展開先>/<アプリ名>.app "/Applications/<アプリ名>.app"`。
3. 署名なしの `.app` なので、ダウンロード由来の隔離属性を外し、ad-hoc 署名を付ける。

   ```sh
   xattr -dr com.apple.quarantine "/Applications/<アプリ名>.app"
   codesign --force --deep -s - "/Applications/<アプリ名>.app"
   ```

   - `gh run download` は curl 系の取得で、通常は隔離属性が付かない見込みだが、付いていると Gatekeeper が止めるので外す（付いていなければ何も起きない。未検証）。
   - Apple Silicon の arm64 実行ファイルは署名が無いと起動しない。`scripts/bundle.sh` が署名していればそのまま使えるが、`.app` を zip に詰め直した後の再署名は `--deep` の ad-hoc で十分（署名が既にあれば `--force` で上書き）。

**手元のキーチェーンに Apple Development 証明書があるとき（既定の手順）**: Actions の成果物を入れ替える前に、手元でその証明書で署名し直す。ビルドは Actions、署名だけ手元という分担になり、識別が「Team ID ＋バンドル ID」で一定になるので、入れ替えのたびに TCC 許可が外れない見込み（mouse-dict-ocr で、手元ビルドの版がこの証明書で署名されていたことを確認。入れ替え後に許可が残るかは次の更新で確かめる）。

```sh
ID=$(security find-identity -v -p codesigning | awk 'NR==1{print $2}')   # 証明書のハッシュ（名前に実名が入るのでハッシュを使う）
codesign --force --deep --sign "$ID" "<展開先>/<アプリ名>.app"
codesign --verify --deep --strict "<展開先>/<アプリ名>.app"
```

古い版は削除せず `~/Backups/` へ移してから置き換える。2026-12-11 の実測では、`gh run download` で取得した zip を展開した `.app` に隔離属性は付いていなかった。

**ad-hoc 署名の注意**: ad-hoc 署名（`-s -`）はコードの識別（designated requirement）が「そのビルドのハッシュ」になり、ビルドごとに変わる。そのため macOS が別のアプリとみなし、**画面収録・アクセシビリティ・フルディスクアクセスなどの TCC 許可が、入れ替えのたびに外れうる**。対策（いずれも未検証。実際の挙動は個別に確かめる）:

- 自己署名の証明書をキーチェーンに作り、手元で `codesign --force --deep -s "<証明書名>"` で署名し直す。証明書が同じなら識別（Team ID なしでも certificate leaf を含む要件）が揃い、許可が残る見込み。署名は手元のコマンド1つなので、重いビルドは Actions のまま、署名だけを手元で行える。証明書の秘密鍵はリポジトリにも Actions にも置かない。
- 入れ替えで許可が外れたら、システム設定で許可し直す（`tccutil reset <サービス> <バンドルID>` で古い項目を掃除してから）。
- Apple Developer の証明書（有料）で署名・公証する案もある。署名用の Secrets を Actions に置くときは §3.6 に従う。

### 3.5 公開リポジトリでの安全な書き方

ワークフローは誰でも読め、ログと成果物も公開される。

- `permissions: contents: read` を既定にする。書き込みが要るジョブだけ、そのジョブで最小の権限を足す。
- `pull_request_target` と `workflow_run` では、PR のコード（`github.event.pull_request.head.*`）を checkout・実行しない。これらは書き込み権限・Secrets 付きで走るため、外部の PR のコードを動かすと乗っ取られる。PR の検査は通常の `pull_request` を使う。
- `self-hosted` ランナーを公開リポジトリで使わない（外部の PR から手元の Mac でコードを実行されうる）。
- Secrets をログに出さない（`echo` しない、`set -x` を避ける、`env` を丸ごと出さない）。ワークフローの `run:` に PR のタイトルやブランチ名などの外部入力を `${{ }}` で直接埋め込まず、`env:` 経由で渡す（コマンド注入の防止）。
- サードパーティの action は信頼できるものに限る（`actions/*`、実績のある `dtolnay/*`・`Swatinem/*` 等）。可能ならタグではなくコミット SHA で固定する（方法は雛形の冒頭のコメント）。
- リポジトリ設定: Settings → Actions → General → 「Fork pull request workflows from outside collaborators」を **「Require approval for first-time contributors」以上**（より厳しくは「all outside collaborators」）にする。「Workflow permissions」の既定は **Read repository contents** にする。
- Actions のログと成果物も公開されるので、個人のデータ（実メール・実ファイル・実名）を使ったテストを流さない。テストは架空のデータだけにする。`actions/checkout` には `persist-credentials: false` を付け、トークンが成果物に混ざらないようにする。

### 3.6 署名用 Secrets を将来使う場合

署名証明書・公証の資格情報を Actions に置くときは、リポジトリ全体の Secrets ではなく **environment**（例: `release`）の Secrets にし、environment に「Required reviewers」とデプロイ対象ブランチ・タグ（`main`、`v*`）の制限を付ける。署名するジョブだけがその environment を指定し（`environment: release`）、PR 由来の実行からは読めないようにする。

### 3.7 利用者に試してもらうテスト用のビルド

利用者が動作を試すためのビルドも、手元ではなく Actions で作る。利用者にビルドのコマンド（`cargo build --release` 等）を渡さない。

1. 試してほしいコミットを push し、`build-macos.yml` を起動する（`gh workflow run build-macos.yml -R <owner>/<repo>`）。成功を `gh run watch --exit-status` で確かめる。
2. `.app` の zip を、プレリリースの添付（`gh release create v<版>-test --prerelease <zip>`）、または Actions の成果物の URL（`https://github.com/<owner>/<repo>/actions/runs/<run-id>`。ダウンロードに GitHub へのログインが要る）として用意する。非公開リポジトリでは成果物・Release とも権限のある利用者だけが取得できる。
3. 利用者へ、リンクと試してほしい項目を渡して依頼する。依頼には次を必ず書く。
   - zip を展開し、`.app` を `/Applications` などへ置く。
   - 署名なしの `.app` なので、開けないときは `xattr -dr com.apple.quarantine <App>.app` で隔離属性を外す（または、システム設定 → プライバシーとセキュリティの「このまま開く」）。
   - 試す項目と、結果の返し方。
4. 非公開リポジトリで macOS ランナーを使うと無料枠の消費が10倍になる。テスト用ビルドは必要なときだけ起動し、枠が足りないときは利用者に確認する。

## 4. 未検証の事項

- `gh run download` で取得した `.app` に隔離属性が付くか、ad-hoc 署名の `.app` を入れ替えたとき TCC 許可がどの程度外れるか、自己署名証明書で許可が保たれるか。
- §2 の手順 3 のコマンド例（履歴全体の検索）は、巨大な履歴では遅い。実運用では `git filter-repo --analyze` やパターンの絞り込みを使う。
- 雛形は actionlint と YAML の構文までの検査。実際に Actions 上で走らせた確認はしていない（最初の利用時に確かめる）。

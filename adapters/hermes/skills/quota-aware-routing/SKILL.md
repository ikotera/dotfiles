---
name: quota-aware-routing
description: Use when delegating or quota is high. Route by difficulty; escalate.
version: 2.1.0
metadata:
  hermes:
    tags: [delegation, model-routing, quota, subscription, escalation]
    related_skills: [advanced-delegation:model-routing]
---

# Quota-aware routing（Claude と ChatGPT の両サブスクリプションの使い分け）

Hermes の指揮は Claude Opus（Claude Max の枠）が担い、実作業はサブエージェントに任せる。サブエージェントも Claude 側のルートを優先する。OpenAI 側（ChatGPT Plus の枠）は、Claude の残り枠が少なくなった緊急時の予備（`openai-backup`）としてだけ使う。設定の正本は `adapters/hermes/scripts/apply-model-routing.sh`、残量の確認は `adapters/hermes/scripts/quota-status.py`。

## いつ使うか
- `delegate_task` を使うとき（毎回）。
- 重い依頼（調査・長文作成・複数の手順・3件以上の並列作業）に入る前。
- サブエージェントの回答が不十分・不正確に見えるとき。
- 上限に近い、または上限に達したというエラーや通知が出たとき。
- コードの分割・実装を伴う作業では、作業の分割と台帳の記録に同梱スキル `advanced-delegation:model-routing` も読み込む。本スキルは残量の判断と、調査・文章作業での格上げの判定を加える。

## ルート（安い順。config の順序が格上げのはしごになる）
| ルート | モデル・エフォート | 枠 | 向く作業 |
|---|---|---|---|
| `quick` | Claude Haiku 5.5・low | Claude | 検索・抽出・短い要約・整形 |
| `standard`（既定） | Claude Sonnet 5.5・medium | Claude | 通常の調査・下書き・複数の手順を踏む作業・定型のコード |
| `deep` | Claude Opus 5.5・high | Claude（減りが速い） | 難しい分析・設計・食い違う情報源・レビュー |
| `fable` | Claude Fable 5.2・high | Claude（Fable 専用の週枠あり） | 最重要の作業だけ: 投資・売買戦略の構築と評価、重要な設計判断、重要な成果物の最終レビュー。定型作業には使わない |
| `openai-backup` | gpt-6.2-sol・medium | OpenAI | 緊急時のみ。Claude の枠が逼迫したとき（自動で振り替わる）か、Claude 側で2回失敗したとき |

## 自分で行うか委任するか

| 依頼の型 | 担当 |
|---|---|
| 会話・質問への回答・道具を1〜2回使う確認 | 自分（指揮役） |
| 道具を3回以上使う見込みの作業、ファイルの変更、調査、テストの作成 | サブエージェント（Claude 側のルート） |
| ユーザーとのやり取りが要る作業 | 自分。ただし手を動かす部分だけ切り出して委任する |

Claude の5時間枠が80%以上なら基準を厳しくし、自分で行うのは会話・質問への回答と道具を1〜2回使う確認だけとし、要約・下書きも委任する（このとき新規の委任は自動で OpenAI 側の `openai-backup` へ回る）。95%を超えそうなら、ユーザーにメインモデルを OpenAI 側へ切り替えるか尋ねる。

委任しても指揮役のターン（指示・確認）は残るため、道具を1〜2回使えば済む作業は委任するとかえって高くつく。

## 手順
1. **残量を見る**: Desktop 右下のチップ（`C` は Claude、`O` は OpenAI）に5時間枠の**使用率**が出る。残りではない。週枠・消費速度・リセット・振替はチップの詳細を見る。必要なら `python3 ~/.hermes/scripts/quota-status.py` でその場の値を確認する（AI を呼ばない）。
2. **配分を決める**: 指揮役は難度でルートを選ぶ。`dotfiles-bridge` は親セッションの活動中に3分ごとに観測し、新規の `delegate_task` だけを次のとおり振り替える。明記のないルートは指定どおり。`option` を省略すると `standard` として扱う。

   | Claude | OpenAI | 自動の振替 |
   |---|---|---|
   | ok / unknown | 問わない | `openai-backup` → `standard`（Claude に余裕があれば OpenAI は使わない）。Fable 週枠が high 以上なら `fable` → `deep` |
   | warn | 問わない | `deep` → `standard`、`fable` → `deep`（Fable 週枠も high 以上なら `standard`）、`openai-backup` → `standard`（Claude の中で軽いモデルへ下げる） |
   | high | ok / warn / unknown | `fable`・`deep`・`standard` → `openai-backup` |
   | high | high / critical | `fable`・`deep` → `standard` |
   | critical | critical 以外 | 全ルート → `openai-backup` |
   | critical | critical | 全ルート → `quick`。リセット時刻を示し、後回しにするかユーザーに尋ねる |

   5時間枠・週枠の厳しい方で判断する。warn は5時間60%・週80%・リセット時の予測85%のいずれか以上。high は順に75%・90%・予測100%以上。critical は5時間90%・週97%のいずれか以上、または枯渇まで15分未満でリセットに間に合わないとき。予測には同じリセット枠の直近15分、5分以上離れた観測値を使う。観測不足なら速度・予測は未確定。予測は速度を最大5時間先までだけ延ばす（週枠を数日先まで延ばすと、短い集中作業だけで数百%になり誤って振り替えるため）。Fable 週枠（`Fable week`、Max では週の上限の一部）は Claude 全体の判定に含めず、`fable` ルートの格下げだけに使う。

   ChatGPT にリセット権が残っていても、自分では使わない（`/usage reset` はユーザーの判断に任せる）。
3. **ルートを選んで委任する**: `delegate_task` の各タスクの `option` に上表のルート名を指定する。依頼文には、目的・受け入れ条件（何がそろえば完了か）・情報源の明記を必ず入れる。
   - 実装を任せるとき（リポジトリの変更）は、依頼文に次を入れる。サブエージェントは会話の経緯を知らないため、欠けると規約違反や作業のやり直しになる。
     - リポジトリの絶対パス、push 先のブランチ、読むべき計画・規約のファイルと節。
     - 要望の原文と、決めた方針（判断はこちらで済ませて渡す）。
     - 実行するテストのコマンドと、「結果の行をそのまま報告する」こと。
     - 完了の手順（計画の更新・版の更新・commit・push）と、コミットしてはいけないファイル。版を上げるスクリプトが commit まで行うプロジェクトでは、「計画のファイルを先に更新し、`git diff --cached --stat` に入っていることを確かめてから版を上げる」と書く。
     - `delegate_task` の `option` には、今のルート名だけを使う（拒否されたら `hermes delegation config --show` で確かめる。ルートの名前は設定の変更で変わる）。
     - 禁止事項（`hermes gateway restart`、`~/.hermes/config.yaml` の変更、実データ・実キャッシュの書き換え）。
     - 報告の形（コミットのハッシュ、変更したファイル、確かめられなかったこと）と、報告の言語（利用者の言語。例: 「報告は必ず日本語で」）。書かないと子は英語で返し、指揮役の翻訳の手間と枠が増える。
   - 利用者が「枠を使い切るまで続けて」と不在中の長い探索を任せたときは、各回の結果を受けるたびに計画への記録だけ済ませて次の回を出し、短い状況報告でターンを終える。Claude 側が逼迫している間は自動で `openai-backup` に振り替わる。OpenAI 側の枠は小さいので、リセット時刻を見て、重い回は Claude のリセット後に回す。
   - ユーザーとのやり取り（要望の転記、方針の判断）は自分で済ませ、手を動かす部分だけを渡す。
   - 独立した作業は、別々のサブエージェントに並行して任せてよい。ただし、同じファイルを触る作業は順に任せる。
   - 子の作業中に指揮役が計画のファイル（PLAN.md 等）を直すときは、`git status` で子がまだそのファイルに触れていないことを確かめ、そのファイルだけを commit・push する。続けて `steer` で「commit の前に `git pull --rebase origin main` し、指揮役の変更を残す」と伝える。伝えないと、子の commit が指揮役の変更を上書きするか、push が拒まれる。
4. **回答を検証する**（サブエージェントの「完了」をそのまま信じない）。次のどれかに当てはまれば不合格とする。
   - 目的や受け入れ条件の一部に答えていない。
   - 根拠（URL・ファイル・実行結果）がない。または、主要な主張を1つ自分で確かめたら食い違った。
   - 内部で矛盾している、既知の事実と合わない、推測を断定している。
   - 本人が失敗や不確かさを認めている。
   - push を伴う作業では、`git fetch` してリモートの先頭（とタグ）が報告のハッシュと一致すること、`git status` に意図しない残りがないこと、主要な変更の差分1〜2か所を自分で確かめる（道具1〜2回で済む）。
   - テストの「N failed」は、失敗したテストだけを変更前（`git worktree add --detach <scratch> HEAD`）と変更後で単独に流し直してから扱いを決める。全件を長時間流すと時間切れで落ちるテストがあり、変更のせいにすると不要なやり直しを命じることになる。両方で通れば一時的な失敗として報告し、変更後だけ落ちるなら不合格にする。
   - 完了通知に「子が結果を読まずに終わったプロセス」の失敗（exit code 1 のテスト等）が付いていたら、報告の「通過」を信じず、そのテストを既定の手順（既定のドライバー・既定のコマンド）で自分で1回流し直す。子が別の手段で通しただけのことがあり、実際の不具合が隠れる。
   - 子がスキル変更の提案を自分で採否判断していないか `~/.hermes/skill-proposals/{applied,rejected}/` を見る。判断は指揮役が行うので、理由に同意できるか確かめ、同意できなければ判断し直す。
   - 長い作業（ソースの修正＋テスト＋push など）を委任したら、ユーザーに実行記録の追い方（`hermes-subagent-tail`、または返ってきた `live_transcripts` のパスへの `tail -f`）を1行添えてターンを終える。ACP 経由のエディタでは委任中の進み具合が見えず、止まっているように見えるため。
5. **原因で分けて対応する**（最大2段まで格上げする。1つのサブタスクにつき計3回まで）
   | 原因 | 対応 |
   |---|---|
   | 依頼文の不足・前提情報の欠落 | 依頼文を直し、**同じルート**でやり直す（格上げしない） |
   | 少しの抜けだけ | `delegate_task(action='continue')` で同じサブエージェントに追加の指示を出す |
   | 浅い・誤り・推論の失敗（モデルの力不足） | **1段上のルート**で再委任する。前回の回答の要点と、何が不十分だったかを依頼文に入れる（最初からやり直させない） |
   | ネットワーク・ツール・一時的なエラー | 同じルートで1回だけやり直す |
   `deep` でも不合格なら `openai-backup` で再委任する（別系統のモデルで見直す）か、手順2で自分で行える範囲なら自分で仕上げる。重要度が高いのに解決しないときは、未解決であることを明示してユーザーに報告する。
6. **記録する**: 各試行（成功も含む）を同梱スキルの台帳に1行ずつ残す。次回以降のルートの提案に使われる。
   `--class` は決まった値だけを受け付ける（code-bugfix・code-feature・code-refactor・code-tests・config-ops・data-extraction・data-migration・data-reshape・deliverable・docs-edit・file-ops・other・research・review・summary・ui-frontend）。
   `python3 ~/.hermes/plugins/advanced-delegation/skills/model-routing/scripts/route_ledger.py add --class <上の値> --difficulty <1-5> --route <ルート> --outcome pass|fail --attempt <n> [--cause model|spec|context|env|flaky] --task "<内容>" --evidence "<確認した方法と結果>"`
7. **報告する**: 子の報告（英語のことが多い）をそのまま貼らず、利用者の言語に直し、利用者向けの構成に書き直してから返す。格上げやり直しをしたときだけ、どのルートで何回やり直したかを1行添える。
   - 子の作業が外部サービスの認証切れ（HTTP 401 など）で止まったら、指揮役がそのサービスのツールを1回軽く呼んでトークンを更新し、同じコマンドを自分で再実行してから報告する。

## 落とし穴
- 使用率が高くても、終了済みの枠・15分を超えて古い状態・設定にない振替先では変更しない。`unknown` は余裕を保証しない。`DOTFILES_HERMES_QUOTA_ROUTING=0` は観測ではなく振替を止める。
- 既に走っている子や `continue`、指揮役のモデルは切り替わらない。Claude の5時間枠が80%以上なら上記の指揮役の基準も適用する。
- 1トークンあたりの安さではなく、合格するまでの総消費で判断する。やり直しが続くなら最初から1段上を選ぶ。
- 依頼文の不足を格上げで補わない。枠を浪費し、計画の穴を隠すことになる。
- バックグラウンドのサブエージェントが動いている間は `hermes gateway restart` をしない（予約もしない）。サブエージェントはゲートウェイの中で動くため、再起動で作業が途中で切れる。プラグインの変更の反映は、すべての委任が終わってから行う。
- ルートや予備の接続先の変更は新しいセッションから反映される。変更後は `route_ledger.py sync-routes` を実行する。
- 台帳（`route_ledger.py`）は config の順序をそのまま格上げのはしごとみなすため、難度4〜5で `fable` や `openai-backup` を提案することがある。`fable` は最重要の作業だけ、`openai-backup` は緊急時だけのルートなので、定型の実装や成果物の作成では採らず、`deep` を使う。
- 補助処理も Claude で動かす（タイトル生成・承認判定は Haiku、圧縮は要約の質を優先して Sonnet）。gpt-6-luna との速さの差は実測で見られなかった（短い依頼で、いずれも3〜6秒）。
- Claude 側の上限で予備の接続先（gpt-6.2-sol）へ自動で切り替わるかは未検証。追加利用の設定が理由でプラグインが自分で止めた場合は、切り替わらない。
- 追加利用（extra usage）はオフのままにする。オンにすると、Opus の長文対応版などで請求が発生しうる。
- モデル名・上限・料金は頻繁に変わる。週次の確認ジョブ「subscription-review」が変更案を出す。反映はユーザーの承認後に、設定スクリプトを直して再実行する形で行う。

## 確認
- `hermes delegation config --show` に5つのルート（`quick`・`standard`・`deep`・`fable`・`openai-backup`）が安い順に並んでいること。
- `python3 ~/.hermes/scripts/quota-status.py` で両方の使用率が出ること。
- Desktop 側も有効にし、チップの値・振替先と `$HERMES_HOME/cache/quota-routing-state.json` を見比べる。実際に別ルートへ振り替えた spawn は `$HERMES_HOME/logs/quota-routing.log` に残る（依頼文は記録しない）。

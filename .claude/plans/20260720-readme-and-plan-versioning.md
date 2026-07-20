# 増分7: README.md 更新 + 計画ファイルの版管理是正（A-1）+ バッチ末尾行の是正

対象ドキュメント: `README_openrouter.md` §📶 依存順序 7、および §積み残し A-1。
本増分をもって OpenRouter 対応の実装は完了し、`feature/openrouter-models` → `main` の
PR を出す。**最終増分**。

| セクション | 内容 |
|-----------|------|
| 目的 | (1) README.md が 2-tier 版の旧構成のままで、`--provider` / OpenRouter / パッケージ化 / バッチ失敗時の挙動を一切反映していない。PR で外から読まれる唯一の入口なので、実装と食い違ったまま出さない。(2) `README_openrouter.md` §積み残し A-1 —「`.gitignore` が `.claude/` を丸ごと無視しているため計画ファイルが版管理されていない。コードから復元できない意思決定の記録が失われる」。(3) 増分6 evaluator 申し送り — バッチ失敗時にも末尾が `✨ ... completed` で終わり、末尾行だけ見るとポジティブに誤読される。 |
| 対象 | `README.md`（全面改訂）／`.gitignore`（無視対象の絞り込み）／`.claude/plans/*.md` 6+1件（追跡開始）／`.claude/settings.json`（追跡するか判断済み: **追跡する**）／`README_openrouter.md`（末尾に完了ステータスを追記）／`opaperidian/cli.py` の `main()` バッチ末尾行／`tests/test_cli.py`（末尾行のテスト追加）／`tests/test_readme.py`（新設・最小） |
| I/O契約 | 下記「I/O契約（コード部）」参照。ドキュメント部は「完了条件」のチェックリストが契約。 |
| RED で書くテスト | 下記「RED で書くテスト」参照 |
| 完了条件(sprint contract) | 下記「完了条件」参照 |
| 参照実装 | なし（移植元なし）。README.md の既存トーン・章構成・絵文字の使い方が「正本」— 章立てと文体は維持し、内容だけ現状に合わせる。 |
| 参照 docs | なし。外部 API スキーマには依存しない（OpenRouter の仕様は増分5で検証済み・`opaperidian/openrouter_provider.py` の module docstring に転記済み。**再検証も再 WebFetch も不要**）。 |
| スコープ外 | 下記「スコープ外」参照 |

---

## 決定事項（planner が確定済み。generator は再検討しない）

### D-1. 計画ファイルの置き場所 — `.claude/plans/` のまま追跡する

`docs/decisions/` へ移さない。理由: `opaperidian/cli.py` の module docstring が
`.claude/plans/20260720-cli-wiring-and-batch-failure-reporting.md` を**パスで参照**して
おり、移動すると参照の張り替えが発生する。追跡が目的であって置き場所の統一は目的でない。

`.gitignore` の 22-23 行目

```
# Claude Code working files (plans, local settings)
.claude/
```

を、**個人設定のみを無視する形**に置き換える。無視するのは `.claude/settings.local.json`
（および `.claude/*.local.json` 相当の個人設定）だけとし、`.claude/plans/` と
`.claude/settings.json` は追跡する。

### D-2. `.claude/settings.json` は版管理に**含めない**（ユーザー決定で planner 案を覆す）

**planner の当初案は「追跡する」だったが、ユーザーの判断により却下された。**
理由: 中身は `WebFetch(domain:openrouter.ai)` の許可であり、秘密情報は無いものの
**権限の付与**である。コミットするとこのリポジトリを clone した人に
「openrouter.ai へのフェッチを無確認で許可する」設定が自動適用される。
権限は各自が自分の環境で明示的に選ぶべきものと判断した。

したがって `.gitignore` では **`.claude/settings.json` も無視対象に含める**。
追跡するのは `.claude/plans/` 配下の計画ファイルのみ。

### D-3. バッチ末尾行は「条件分岐」で是正する（削除しない）

`opaperidian/cli.py` の `main()` から末尾行を消すのではなく、失敗有無で文言を変える。
`PaperAnalyzer.batch_analyze` 側の詳細サマリ（`Succeeded:` / `Failed:` / `Total cost:`）は
**一切変更しない**。CLI 側は「最後の1行」の印象だけを是正する。

### D-4. `README_openrouter.md` は**リポジトリに残す**（削除も統合もしない）

役目を終えた作業用ドキュメントだが、設計意図・却下した選択肢・既知リスクの記録として
価値がある。加えて `opaperidian/openrouter_provider.py` の docstring が
`README_openrouter.md §🏗️ OpenRouterProvider` を参照している（3箇所）。
**リネーム・移動はしない**（docstring 参照を壊さないため）。
代わりに、ファイル冒頭に「このドキュメントは 2026-07-20 に完了。現在の使い方は
README.md を参照」というステータス行を1〜3行で追記し、§📶 依存順序の 1〜7 と
積み残し A-1 / A-2 に完了マークを付ける。**設計方針の本文は書き換えない**
（当時の判断の記録なので、後知恵で上書きしない）。実装が README_openrouter.md の
記述と食い違っている箇所（例: `usage: {"include": true}` は非推奨のため削除された）は、
本文を書き換えず、ステータス欄に「実装との差分は各モジュールの docstring が正」と
1行で注記する。

### D-5. README.md は日本語・既存の章構成を維持する

見出しの絵文字（🎯 🛠️ 🚀 💫 🎛️ 🔮 📁 🤝 📜）と章順を保つ。新設が必要なのは
**プロバイダ選択**の説明のみ。既存章に収まるならわざわざ章を増やさない。
英語版は作らない。「🔮 拡張案」の内容は今回触らない。

---

## I/O契約（コード部）

### `opaperidian.cli.main(argv) -> int`（バッチ経路の stdout 契約）

入力: 既存どおり（変更なし）。戻り値の終了コードも**変更しない**
（失敗が1件でもあれば 1、全件成功なら 0、PDF 0件なら 0）。

変更するのは `analyzer.batch_analyze(...)` 呼び出し後に stdout へ出す最終行のみ:

| 条件 | 最終行 |
|---|---|
| 失敗0件 | `✨ Batch processing completed: {N} papers processed`（現状維持・文言そのまま） |
| 失敗1件以上 | `✨` で始まらず、失敗件数 `{failed}` と総数 `{N}` を含む、警告と読める1行（例: `⚠️  Batch processing finished with failures: {failed}/{N} papers failed`） |

- `N` は `len(results)`、`failed` は `entry.error is not None` の件数（既存の算出をそのまま使う）。
- 出力先は stdout（現状どおり）。stderr には出さない。
- 例外送出・戻り値・`batch_analyze` の呼び出し方は変えない。

### `tests/test_readme.py`（新設）

README.md をテキストとして読み、**実装側の定義を import して**照合する。
README の文言そのものはテストしない（文章はレビュー対象であってテスト対象ではない）。

- CLI オプション: `cli.build_parser().format_help()` から長オプション（`--xxx` 形式）を
  抽出し、**各オプション文字列が README.md 本文に現れること**を検証する。
  方向は「パーサ → README」の片方向のみ（README には `paper_analyzer.py`
  シンプル版の `--system-prompt` 等も載るため、逆方向は検証しない）。
  `--help` は除外してよい。
- 環境変数名: `cli.PROVIDER_API_KEY_ENV` の **値**（`ANTHROPIC_API_KEY` /
  `OPENROUTER_API_KEY`）が README.md 本文に現れること。
  **テスト側にキー名の文字列リテラルを書かず、定数を import して回す。**
- README.md のパスはテストファイルからの相対（リポジトリルート）で解決する。
  カレントディレクトリに依存させない（`tests/test_cli.py` は `monkeypatch.chdir`
  を使っているので、同じ流儀を持ち込まない）。

型注釈は strict（`Any`・型アサーション禁止）。

---

## RED で書くテスト

コードで固定するのは「バッチ末尾行」と「README とパーサの機械的な整合」の2点だけ。
README の文章内容は完了条件のチェックリストで目視判定する（テストにしない）。

`tests/test_cli.py` に追加:

- `test_batch_failure_tail_line_is_not_celebratory`
  - 入力: `FakeProvider(fail=True)`、PDF 2件のフォルダ、`--batch` + `--output`。
  - 期待: 終了コード 1（既存契約の再確認）。かつ **stdout の最終非空行が `✨` で
    始まらない**こと、その行に失敗件数が含まれること。
  - 注意: `batch_analyze` 側が出す `Failed: 2` に当たって偽陽性で通らないよう、
    **最終行**を取り出して検証すること（`in captured.out` では不十分）。
- `test_batch_success_tail_line_unchanged`
  - 入力: `FakeProvider()`（成功）、PDF 1件。
  - 期待: 終了コード 0、stdout の最終非空行が `✨` で始まり、`1` 件処理を示すこと。
    （現状の文言を回帰として固定する）

`tests/test_readme.py`（新規）:

- `test_readme_documents_every_cli_option`
  - 入力: `cli.build_parser()` のヘルプから抽出した長オプション集合。
  - 期待: すべて README.md に出現する。**RED の時点で `--provider` が無いので落ちる**
    （これが README 更新の駆動テストになる）。
- `test_readme_documents_every_provider_api_key_env`
  - 入力: `cli.PROVIDER_API_KEY_ENV` の値。
  - 期待: すべて README.md に出現する。**RED では `OPENROUTER_API_KEY` が無く落ちる**。

RED を先に確認してから GREEN（README 本文の更新・`main()` の分岐追加）へ進むこと。

---

## README.md 更新: 差分の洗い出し作業（generator がやること）

**「README.md の各記述を、実装ファイルと一つずつ突き合わせる」作業を明示的に行う。**
最低限、以下の突き合わせ先を読むこと: `opaperidian/cli.py`、`opaperidian/analyzer.py`、
`opaperidian/cost.py`、`opaperidian/openrouter_provider.py`（module docstring と定数）、
`pyproject.toml`、リポジトリのファイル一覧。

planner が事前に確認した既知の食い違い（**これで全部とは限らない。洗い出しは
generator の責務**）:

1. **冒頭説明**（L5）「ClaudeのFiles APIを活用した」→ Anthropic 固定の説明。
   Anthropic 直（Files API）と OpenRouter 経由の2プロバイダ対応であることを1文で。
2. **技術スタック / Dependencies**（L21-25）`httpx` が無い。`pathlib` / `datetime` は
   標準ライブラリで依存関係ではない。dev 依存（pytest / mypy）にも触れていない。
   `pyproject.toml` を正として書き直す。
3. **セットアップ §2 API設定**（L44-48）`ANTHROPIC_API_KEY` のみ。`--provider openrouter`
   を使う場合は `OPENROUTER_API_KEY` が必要（`cli.PROVIDER_API_KEY_ENV`）。
4. **使い方 / 2-tier版**（L73-94）`--provider` の例が無い。OpenRouter は
   **既定モデルを持たず `--tier1-model` / `--tier2-model` が必須**
   （`cli.PROVIDER_DEFAULT_MODELS` に `openrouter` を入れていない。理由は
   `cli.py` module docstring に記載）。この「なぜ既定を置かないか」も1〜2行で README に。
   モデル slug は OpenRouter 形式（例: `anthropic/claude-...`, `google/...`）。
5. **コマンドオプション**（L137-151）`--provider anthropic|openrouter`（既定 `anthropic`）が無い。
   `--tier1-model` / `--tier2-model` の既定の説明が「プロバイダ依存」に変わっている。
   `--keep-file` の説明「Files API上のファイル保持」は Anthropic 固有
   （OpenRouter では `release_document` が no-op）。
6. **コスト追跡**（L153-160）`MODEL_PRICING` に無いモデルは `$0.0000` ではなく `n/a`
   になり、合計は既知分のみ（`cost.format_cost_report`）。OpenRouter はプロバイダが
   返す実コスト（公式ドキュメント上の単位は「クレジット」）をそのまま表示する。
7. **バッチ処理の挙動**（記載なし）失敗した論文は `.md` を書き出さず、サマリに
   `Succeeded` / `Failed` が出る。**1件でも失敗すれば終了コードは 1**。
8. **プロジェクト構造**（L182-198）`opaperidian/` パッケージ（`cli.py` / `analyzer.py` /
   `provider.py` / `anthropic_provider.py` / `openrouter_provider.py` / `cost.py`）、
   `tests/`、`README_openrouter.md`、`.claude/plans/` が無い。
   `paper_analyzer_improved.py` は**薄いエントリポイント**に変わっている
   （「2-tier版: Sonnet→Opus + コスト追跡」という説明はもう正しくない）。
9. **`paper_analyzer.py`（シンプル版）と `main.py`** は Anthropic 専用のまま据え置き。
   README の該当記述が現状と食い違っていないか確認し、
   **「シンプル版はプロバイダ選択に非対応」**と明記する（`--provider` がどちらに
   効くのか読者が誤解しないように）。
10. **OpenRouter の PDF 処理**: `file-parser` プラグインの engine は
    `cloudflare-ai`（無料）固定で、**CLI から変更できない**
    （`openrouter_provider.DEFAULT_PDF_ENGINE`）。有料エンジンに黙って落ちないための
    既定であること、有料エンジンの課金はコストレポートに現れないことを一言。
11. **実 API 疎通の状態**: 全テストはネットワークを叩かないダブルに対して緑であり、
    OpenRouter 経路の実 API 疎通実績はまだ無い（`README_openrouter.md` 既知リスク）。
    これを README に**正直に1行残す**（利用者が最初の1回を慎重に試せるように）。
12. **開発者向け**: `uv run pytest -q` / `uv run mypy` が緑であること、TDD 前提で
    あることを短く（「🤝 Contributing」に1〜3行）。設計判断の記録が
    `.claude/plans/` と `README_openrouter.md` にあることへのリンクもここに。

上記 1-12 を含む差分表（README の該当箇所 → 突き合わせ先 → 修正内容）を作ってから
本文を書き換えること。差分表は成果物として残さなくてよい（作業手順としての要求）。

---

## 完了条件（sprint contract）

evaluator は以下を二値で判定する。

**コード部**

- [ ] `uv run pytest -q` が緑。テスト総数が 82 → **86 以上**（新規4本以上）。
- [ ] `uv run mypy` が strict で緑（`files` の設定は変更しない）。
- [ ] `cli.main()` のバッチ経路で、失敗1件以上のとき stdout の**最終非空行が `✨` で
      始まらず**、失敗件数を含む。失敗0件のときは既存文言
      `✨ Batch processing completed: {N} papers processed` のまま。
- [ ] 終了コードの契約は不変（失敗あり=1 / 全件成功=0）。
- [ ] `PaperAnalyzer.batch_analyze` は**未変更**。
- [ ] `tests/test_readme.py` が `cli.PROVIDER_API_KEY_ENV` を import して照合しており、
      `"ANTHROPIC_API_KEY"` / `"OPENROUTER_API_KEY"` の**文字列リテラルをテストに書いていない**。

**ドキュメント部（README.md）**

- [ ] 上記「差分の洗い出し」1〜12 のすべてが README.md に反映されている。
- [ ] 章見出しの構成と絵文字の使い方が既存を踏襲している（章の削除・英語化をしていない）。
- [ ] README.md に書かれた CLI コマンド例が、`cli.build_parser()` の受け付ける引数だけで
      構成されている（存在しないオプション・存在しない `choices` 値を書いていない）。
- [ ] README.md に書かれた既定モデル名が `cli.PROVIDER_DEFAULT_MODELS` と一致し、
      OpenRouter については「既定なし・明示必須」と書かれている。

**版管理部（A-1）**

- [ ] `.gitignore` が `.claude/` 丸ごとではなく、`.claude/settings.json` と
      個人設定（`.claude/settings.local.json` 等）のみを無視している
      （D-2 のユーザー決定を反映）。
- [ ] `.claude/plans/` 配下の計画ファイル（本ファイルを含め **7件**）がステージされ、
      コミット対象に入っている。`git status` / `git check-ignore .claude/plans/<file>` で
      無視されていないことを確認済み。
- [ ] `.claude/settings.json` が**追跡対象に入っていない**（D-2 のユーザー決定。
      `git check-ignore .claude/settings.json` が無視を報告すること）。
- [ ] コミット前に計画ファイル7件を **秘密情報スキャン**済み（API キー・トークン・
      `.env` の中身・個人の絶対パスが含まれていないこと）。含まれていた場合は
      **コミットせず報告**する（planner の判断を仰ぐ）。
- [ ] `.gitignore` 自身が `.gitignore` に列挙されている（1-2行目「ignore myself」）ため、
      **`.gitignore` の変更が追跡されるかを `git ls-files --error-unmatch .gitignore` で
      確認し、結果を報告**する。追跡されていなかった場合でも「ignore myself」の行は
      **触らない**（ユーザーの明示的な設定であり本増分のスコープ外）。ローカルで
      無視が解除されていれば A-1 の目的（計画ファイルのコミット）は達成される。

**README_openrouter.md**

- [ ] 冒頭に完了ステータス（2026-07-20 完了・現在の使い方は README.md 参照・
      実装との差分は各モジュールの docstring が正）が追記されている。
- [ ] §📶 依存順序 1〜7 と積み残し A-1 / A-2 が完了として記録されている。
- [ ] 設計方針の本文（§🏗️ 等）が書き換えられていない。ファイル名・パスも変更されていない。

**コミット**

- [ ] コミットは**承認を待ってから**行う（CLAUDE.md）。PR 作成もユーザー承認後。

---

## スコープ外

- `paper_analyzer.py`（シンプル版）と `main.py` の変更。Anthropic 専用のまま据え置き。
  README の記述の**正確性確認のみ**行う。
- `prompts/` 配下・`obsidian_note_template.md` の変更。
- `PaperAnalyzer.batch_analyze` のサマリ出力の変更（CLI 側の末尾1行だけを直す）。
- OpenRouter の PDF エンジンを CLI から選べるようにすること（README に「固定である」
  と書くだけ。フラグ追加は将来増分）。
- `MODEL_PRICING` への新世代モデル追加。
- 実 API への疎通確認（ネットワークを叩くテストは追加しない）。
- README の英語版作成、章構成の刷新、「🔮 拡張案」の書き換え。
- README 本文の文章そのものをテストで固定すること（機械照合はオプション名と
  環境変数名の2点に限る。これ以上の README テストは追加しない）。
- `.claude/` 配下のうち計画ファイルと `settings.json` 以外を追跡すること。
- `README_openrouter.md` の削除・リネーム・README.md への統合。

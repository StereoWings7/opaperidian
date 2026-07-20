# 増分6: CLI 配線（`--provider`）+ `batch_analyze` の失敗報告是正（A-2）

対象ドキュメント: `README_openrouter.md` §📶 依存順序 6、§🏗️ 設計方針/CLI、
§✅ 振る舞いチェック 6、§積み残し A-2。

| セクション | 内容 |
|-----------|------|
| 目的 | 依存順序の最上流未着手項目が 6「CLI 配線」であり、ここでプロバイダ選択・キー名・既定モデル・フロントマターを結線して初めて OpenRouter が実行経路に乗る。同時に、README が「増分6で是正する」と名指しした A-2（全件失敗でも「N件成功」と報告される）を直す。OpenRouter が実行経路に乗ると踏みやすくなる不具合であり、結線と同一増分で閉じる必要がある。 |
| 対象 | 新規 `opaperidian/cli.py`（テスト可能な小関数群 + `main`）、既存 `opaperidian/analyzer.py`（A-2 と `provider` フロントマター）、既存 `paper_analyzer_improved.py`（薄いエントリポイントに縮退）、新規 `tests/test_cli.py`、既存 `tests/test_analyzer.py`（A-2 に伴う期待値更新） |
| I/O契約 | 下記「I/O契約 詳細」 |
| RED で書くテスト | 下記「RED で書くテスト」 |
| 完了条件(sprint contract) | 下記「完了条件」 |
| 参照実装 | `paper_analyzer_improved.py`（現行 `main()`。argparse の引数名・ヘルプ・進捗表示文言はそのまま流用。`ANTHROPIC_API_KEY` 直読みと `sys.exit(1)` 直呼びは `cli.py` の関数へ移す）／`opaperidian/analyzer.py` `analyze_paper` 末尾の `except Exception` ブロック（**削除**）と `batch_analyze` の `status: "success"` 固定（**削除**） |
| 参照 docs | なし。外部 API スキーマには触れない増分（プロバイダ実装は増分3/5で検証済み・変更しない）。OpenRouter のモデル slug は catalogue が可変なため**既定値を持たせない**方針（下記「既定モデルの決定」）とし、slug の一次情報参照は不要にした。 |
| スコープ外 | 下記「スコープ外」 |

---

## 既定モデルの決定（planner が確定。generator の裁量に落とさない）

| provider | 環境変数 | tier1 既定 | tier2 既定 |
|---|---|---|---|
| `anthropic`（`--provider` の既定値） | `ANTHROPIC_API_KEY` | `claude-sonnet-4-6` | `claude-opus-4-6` |
| `openrouter` | `OPENROUTER_API_KEY` | **既定なし（明示必須）** | **既定なし（明示必須）** |

- anthropic 側は現行どおり（外部挙動の不変）。
- openrouter 側に既定を置かない理由:
  1. OpenRouter のモデル slug は catalogue 側で随時入れ替わり、こちらで固定した slug が
     いつ無効になるか制御できない。無効 slug を既定にすると「無指定で動くように見えて
     実行時に失敗する」状態になる。
  2. **課金は選択したモデルに従って外部で発生する。** 誰もレビューしていない既定モデルで
     黙って課金されるより、明示を要求する方が安全。
  3. `README_openrouter.md` §🏗️ CLI が固定しているのは anthropic 側の既定のみ。
- 既定なしの実現方法: argparse 側の `--tier1-model` / `--tier2-model` の `default` は
  `None` にし、**parse 後にプロバイダを見て解決する純関数**で埋める（argparse は
  他引数に依存した既定値を表現できないため）。
- `--tier tier1` のように tier2 を使わない実行でも、openrouter では**両方を必須**とする
  （合否基準を二値に保つため。緩和したくなったら次の増分で検討）。

## I/O契約 詳細

### `opaperidian/cli.py`

公開する要素（名前は下記を採用。テストが import する）:

- モジュール定数: プロバイダ名 → 環境変数名の対応（`anthropic` → `ANTHROPIC_API_KEY`、
  `openrouter` → `OPENROUTER_API_KEY`）。プロバイダ名 → 既定モデル（anthropic のみ）。
  `--provider` の choices はこの対応表から導出し、プロバイダ名の文字列リテラルを
  複数箇所に散らさない。
- 設定不備を表す例外型（1つ。`Exception` 派生）。メッセージは利用者向け 1 行。
  この型が送出されたら CLI は `stderr` に `ERROR: {メッセージ}` を出して終了コード 1。
- 引数パーサを組み立てる関数: 引数なし → `argparse.ArgumentParser`。
  現行 `main()` の引数定義をそのまま移す（`pdf_path` 位置引数、`--language`、
  `--keep-file`、`--tier1-prompt`、`--tier2-prompt`、`--tier1-model`、`--tier2-model`、
  `--tier`、`--batch`、`--output`）＋ `--provider`（choices は上記2つ、既定 `anthropic`）。
  `--tier1-model` / `--tier2-model` の `default` は `None` に変更する。
- モデル解決の純関数: 入力 `(provider: str, tier1_model: str | None, tier2_model: str | None)`
  → 出力 `tuple[str, str]`（tier1, tier2 の順）。明示指定があれば常にそれを優先。
  openrouter で `None` が残ったら設定不備例外（メッセージに `--tier1-model` /
  `--tier2-model` と `openrouter` を含む）。
- プロバイダ生成関数: 入力 `(provider: str, env: Mapping[str, str])` → 出力 `PaperProvider`。
  **`os.environ` を直接読まない**（呼び出し側が渡す）。キー未設定または空文字なら
  設定不備例外で、**メッセージに当該プロバイダの環境変数名の文字列を含む**。
  生成は `AnthropicProvider.from_api_key` / `OpenRouterProvider.from_api_key` に委譲し、
  ネットワークは発生しない。
- `main(argv: Sequence[str] | None = None) -> int`: 終了コードを**返す**（`sys.exit` を
  呼ばない）。`load_dotenv()` はこの関数の中でのみ呼び、その後の `os.environ` を
  プロバイダ生成関数へ渡す。成功 0、エラー 1。

### `paper_analyzer_improved.py`

`if __name__ == "__main__": raise SystemExit(cli.main())` 相当の薄いエントリポイントのみ。
`main` を再エクスポートしてよい。argparse / 環境変数 / 例外処理のロジックは残さない。

### `opaperidian/analyzer.py`（A-2）

**破壊的変更を2点入れる。後方互換は取らない**（利用者は本リポジトリ内の CLI のみ）。

1. `analyze_paper(...) -> str` は**失敗時に例外をそのまま送出する**。
   `"# Error\n\n分析中にエラーが発生しました: ..."` を返す経路は**削除**する。
   戻り値の型（`str`）は変えない。`prepared_document` による `release_document` の
   保証（例外時でも呼ばれる）は現状どおり維持される。
2. `batch_analyze` の戻り値を `list[dict[str, str]]` から
   **frozen dataclass のリスト**に変える。フィールド:
   - `pdf: str`（入力 PDF のファイル名）
   - `output: str | None`（書き出した `.md` のファイル名。失敗時は `None`）
   - `error: str | None`（失敗時の `str(例外)`。成功時は `None`）
   - 成否は `error is None` で判定する（`status` 文字列は廃止）。派生プロパティを
     生やすかは generator の裁量。
3. `PaperAnalyzer.__init__` に**キーワード必須引数 `provider_name: str` を追加**する
   （既定値なし）。フロントマターの `provider:` 行に出す。`PaperProvider` Protocol は
   変更しない（表示上の関心をプロバイダ契約に混ぜない）。

フロントマターのキー順は `created` / `tags` / `source` / `provider` / `tier1_model` /
`tier2_model`（`provider` を `source` の直後に追加。既存キーは変えない）。

## RED で書くテスト

TDD の順序として **(1) analyzer 側 → (2) CLI 側** の2段で RED→GREEN を回す
（コミットを分けてよい。ただし各段で `pytest` / `mypy` 緑）。

### (1) `tests/test_analyzer.py`（A-2 + フロントマター）

既存の `FakeProvider` / `make_analyzer` を流用する。`make_analyzer` に
`provider_name` を渡す（既定 `"fake"` 程度）。

- `test_analyze_paper_propagates_provider_error` — `complete` が `RuntimeError("boom")`
  を送出する provider で `analyze_paper` を呼ぶと `RuntimeError` が伝播する
  （`pytest.raises`）。既存 `test_release_document_called_even_when_completion_raises`
  は「例外が伝播しても `release` がちょうど1回呼ばれる」形に**書き換える**
  （`"# Error"` 文字列の assert は削除）。
- `test_batch_analyze_failed_paper_writes_no_output_file` — 2本の PDF、1本目の
  Tier 1 が例外。出力フォルダに `.md` は**1つだけ**（成功した方のみ）存在する。
- `test_batch_analyze_reports_failure_entry` — 上記と同じ状況で、失敗エントリは
  `output is None` かつ `error` に例外メッセージ（`"boom"`）を含み、成功エントリは
  `error is None` かつ `output` が書き出したファイル名と一致する。
- `test_batch_analyze_continues_after_failure` — 1本目が失敗しても2本目が分析される
  （`provider.calls.count("complete")` と結果件数で確認）。戻り値の件数は
  常に入力 PDF 件数と等しい。
- `test_batch_summary_reports_success_and_failure_counts` — `capsys` で、
  サマリに成功件数と失敗件数が**別々に**現れる（`Succeeded: 1` / `Failed: 1` の
  部分一致で固定する）。失敗が1件以上あるとき、成功を断定する文言
  （`Batch analysis complete!`）は出さない。
- `test_partial_cost_of_failed_paper_is_counted_in_total` — Tier 1 成功
  （`cost_usd=0.001`）→ Tier 2 で例外、の1本のみ。合計コスト表示に `0.0010` が
  現れる（すでに発生した課金を隠さない）。
- `test_batch_frontmatter_contains_provider` — `provider_name="openrouter"` で
  生成した analyzer の出力 `.md` に `provider: openrouter` 行が含まれ、
  既存の `source:` / `tier1_model:` / `tier2_model:` 行も残っている
  （既存 `test_batch_analyze_writes_frontmatter_and_returns_entries` を
  新しい戻り値型に合わせて更新し、`status` の assert を置き換える）。

### (2) `tests/test_cli.py`（新規）

ネットワーク禁止。`main` は `argv` を明示で渡し、環境は `monkeypatch.setenv` /
`delenv` で制御する（`load_dotenv` が実 `.env` を読み込む可能性があるため、
**テストでは `cli` モジュールが参照する `load_dotenv` を monkeypatch で無効化**し、
`monkeypatch.chdir(tmp_path)` も併用して開発者の `.env` に依存しないこと）。

- `test_default_provider_is_anthropic` — パーサの既定 `provider` が `"anthropic"`。
- `test_anthropic_default_models_unchanged` — モデル解決関数が
  `("anthropic", None, None)` に対し `("claude-sonnet-4-6", "claude-opus-4-6")` を返す。
- `test_explicit_models_override_defaults` — `("anthropic", "m1", "m2")` →
  `("m1", "m2")`。
- `test_openrouter_requires_explicit_models` — `("openrouter", None, None)` で
  設定不備例外。メッセージに `--tier1-model` を含む。片方だけ指定でも例外。
- `test_openrouter_provider_is_built_for_provider_flag` — `OPENROUTER_API_KEY` を
  与えてプロバイダ生成関数を呼ぶと `OpenRouterProvider` のインスタンスが返る
  （`isinstance`）。anthropic 側も同様に `AnthropicProvider`。
- `test_missing_key_message_names_the_selected_provider_key` — 環境が空のとき、
  `anthropic` では `ANTHROPIC_API_KEY`、`openrouter` では `OPENROUTER_API_KEY` を
  **含み、他方のキー名を含まない**メッセージで例外。
- `test_main_returns_1_and_prints_key_name_when_key_missing` — `main([...])` が
  `1` を返し、`capsys` の `stderr` にキー名が出る。`SystemExit` は送出しない。
- `test_main_returns_1_when_batch_without_output` — 現行の
  `--output is required for batch processing` 相当を終了コード 1 で維持。
- `test_main_returns_1_when_any_paper_fails_in_batch` / 単発実行で例外時も `1`。
  成功時は `0`。ここは `cli` が構築する analyzer をダブルに差し替えられる形で
  書く（差し替え口の作り方は generator の裁量。`monkeypatch` でモジュール属性を
  差し替える／`main` に生成関数を注入可能にする、いずれでもよい）。

## 完了条件（sprint contract）

すべて二値で判定できること。`uv run pytest -q` と `uv run mypy` が緑であることに加え:

1. `--provider openrouter` を与えたとき `OpenRouterProvider` が構築される
   （README §✅6「`--provider openrouter` で OpenRouterProvider が構築される」）。
2. 対応するキーが無いとき、**そのキー名を含む**エラーメッセージで終了コード 1
   （README §✅6「対応するキーが無いときに、そのキー名を含むエラーで終了する」、
   §🏗️ CLI「APIキー未設定時のエラーメッセージは、選択したプロバイダのキー名を出す」）。
3. anthropic の既定モデルは `claude-sonnet-4-6` / `claude-opus-4-6` のまま
   （README §🏗️ CLI）。openrouter は無指定なら明示を促すエラーで終了コード 1。
4. 出力 Markdown のフロントマターに `provider` 行が入る（README §🏗️ CLI）。
5. `analyze_paper` は失敗を文字列で返さず例外を伝播する。`batch_analyze` は
   **失敗した論文の `.md` を書き出さず**、結果エントリを失敗として返し、サマリで
   成功件数と失敗件数を分けて表示する。失敗が1件以上あれば CLI の終了コードは 1
   （README §積み残し A-2「全件 API エラーでも『N件成功』と報告され、エラー文だけの
   成果物が生成される」の解消）。
6. `paper_analyzer_improved.py` に argparse / 環境変数読み取り / 例外処理のロジックが
   残っていない（`opaperidian/cli.py` へ移設済み）。
7. `mypy` の `files` 設定は現状維持で、新規 `opaperidian/cli.py` と `tests/test_cli.py` も
   strict で緑。`Any` / 型アサーションを使わない。

## スコープ外

- `README.md` の更新、`.claude/plans/` の版管理是正（A-1）— **増分7**。
- `PaperProvider` Protocol への `name` 追加、`release_document` 以外の契約変更。
- `--pdf-engine` 等 OpenRouter 固有オプションの CLI 公開（増分5で明示的に
  スコープ外とした。既定 `cloudflare-ai` のまま）。
- `--batch` 指定時にも `pdf_path` 位置引数が必須である現行の使い勝手の悪さ。
  今回は維持する（テストではダミーの `pdf_path` を渡す）。将来増分で検討。
- リトライ／部分再実行、失敗した論文の一覧ファイル出力。
- `paper_analyzer.py`（シンプル版）・`main.py`（README §🧱 スコープで対象外）。
- 応答の先頭コンテンツブロックが `text` を持たない場合のリカバリ（既知リスクとして記録済み）。

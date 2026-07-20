# 増分4: PaperAnalyzer をプロバイダ経由に付け替え

作成日: 2026-07-20 / 対象ドキュメント: `README_openrouter.md` §📶-4, §✅-5

| セクション | 内容 |
|-----------|------|
| 目的 | README §📶-4「`PaperAnalyzer` をプロバイダ経由に付け替え（Anthropic 固有語彙の除去）」。増分2・3で用意した `PaperProvider` / `AnthropicProvider` を実際に使う唯一の消費者を作り、§✅-5 の4項目をダブルで固定する。ここまでで外部から見た Anthropic 実行パスは不変（§📶「1〜4 は外部から見た挙動を変えない」）。 |
| 対象 | 新規 `opaperidian/analyzer.py`（`PaperAnalyzer` を移設）／既存 `paper_analyzer_improved.py` は **CLI エントリポイントのみ**に痩せる（`main()` + `from opaperidian.analyzer import PaperAnalyzer`）／新規 `tests/test_analyzer.py`／`pyproject.toml` の mypy `files` に `paper_analyzer_improved.py` を追加 |
| I/O契約 | 下記「I/O契約」節 |
| RED で書くテスト | 下記「RED で書くテスト」節 |
| 完了条件 | 下記「完了条件」節 |
| 参照実装 | `paper_analyzer_improved.py`（現行 `PaperAnalyzer`）が正本。`upload_pdf` / `_call_api` / `delete_file` / `list_files` は**削除**し、`AnthropicProvider` 呼び出しに置換。`analyze_tier1` / `analyze_tier2` / `analyze_paper` / `batch_analyze` は挙動を保ったまま移設。プロンプト文言・tier ラベル（`"Tier 1"` / `"Tier 2"`）・コストレポート連結位置・エラー時の戻り文字列は**一字一句変えない**。 |
| 参照 docs | なし（この増分でプロバイダ実装・SDK スキーマに触れない） |
| スコープ外 | 下記「スコープ外」節 |

---

## 移設の判断（増分1・2 evaluator からの申し送りへの回答）

- `PaperAnalyzer` は **`opaperidian/analyzer.py` へ移設**し、strict mypy 対象（`files = ["opaperidian", "tests"]`）に自動的に入れる。
- `paper_analyzer_improved.py` は **ファイル名・実行方法を維持**（README ゴールが
  `uv run python paper_analyzer_improved.py paper.pdf` を明示）。中身は `main()` と
  argparse 定義だけになる。この薄くなった状態で mypy `files` に**追加する**
  （`main() -> None` の注釈を付ければ strict を通る想定。argparse の `Namespace`
  属性アクセスは strict の既定設定では許容される）。
- 依存の向き: `paper_analyzer_improved.py` → `opaperidian.analyzer` / `opaperidian.anthropic_provider`。
  逆向きの import は作らない。

## 責務境界（この増分で確定させる）

| 関心事 | 担当 |
|---|---|
| PDF のアップロード／base64 化／削除 | provider（既存） |
| API 呼び出し・トークン数・コスト算出 | provider（既存） |
| プロンプト読み込み、tier の合成順序、`CostEntry` の蓄積、コストレポート連結、進捗表示 | `PaperAnalyzer` |
| APIキー取得・provider 生成・argparse・ファイル出力先の決定 | CLI（`main()`） |

### 進捗 print の帰属（論点への回答）

- 進捗表示は **`PaperAnalyzer` の責務**とする。provider は print しない（増分3で
  `release_document` の失敗警告のみ provider 側に残した。これは維持）。
- ただし文言は **プロバイダ非依存の語彙**にする。`file_id` / `Uploading to Files API` /
  `Deleted file: <id>` のような Anthropic 固有語彙・不透明ハンドルの露出は禁止。
  `DocumentRef.filename` は表示してよい（`handle` は表示しない）。
- 現行の `✅ Uploaded with ID: <file_id>` と `🗑️  Deleted file: <file_id>` の
  **成功時 print は廃止**する（ハンドルを露出するため）。これは受け入れる出力差分。
  失敗時の `⚠️  Failed to delete file ...` は provider 側に既にあるので不変。
- 残す/置き換える進捗（意味を保つ）: 処理開始（PDF ファイル名）／文書準備中／
  tier ごとの「呼び出し開始（モデル名つき）」／「完了（in/out トークン + 金額）」。
- テストでは**完全一致文字列を固定しない**（過剰拘束を避ける）。固定するのは
  「PDF ファイル名が出る」「tier ラベル・モデル名・`format_cost_amount` の出力が出る」
  「ハンドル文字列が出ない」の3点のみ。

## I/O契約

### `PaperAnalyzer.__init__`

- 入力: `provider: PaperProvider`（必須・第1引数）、`tier1_model: str` / `tier2_model: str`
  （**必須キーワード**。既定値を持たせない）、`tier1_prompt_path: str | None = None`、
  `tier2_prompt_path: str | None = None`。
- `api_key` 引数は削除（provider 生成は CLI の責務）。
- `claude-sonnet-4-6` / `claude-opus-4-6` という既定値は `analyzer.py` に**書かない**
  （argparse の既定値として CLI 側にのみ残す＝外部挙動は不変）。これが
  「Anthropic 固有語彙の除去」の二値判定点のひとつ。
- 属性: `tier1_model` / `tier2_model` / `tier1_prompt` / `tier2_prompt` /
  `costs: list[CostEntry]`（初期 `[]`）。
- プロンプト読み込みは現行 `_load_prompt` の挙動を維持（`path or fallback`、
  fallback は `prompts/system_prompt_tier1.md` / `..._tier2.md`、
  未発見時は同文言の `FileNotFoundError`）。

### `analyze_tier1` / `analyze_tier2`

- 入力: `document: DocumentRef`（現行の `file_id: str` を置換）、
  `analyze_tier2` は加えて `tier1_result: str`、両者とも `language: str = "ja"`。
- 出力: `str`（`CompletionResult.text` そのまま）。
- 副作用: `provider.complete(model=..., system=<tier のシステムプロンプト>,
  user_text=<現行の text ブロック文字列と同一>, document=document)` を1回呼び、
  `cost_entry_from_completion("Tier 1"|"Tier 2", model, result)` を `self.costs` に append。

### `analyze_paper`

- 入力: `pdf_path: Path`（**現行の `str` から `Path` へ是正**。増分2 planner が発見した
  `batch_analyze` との型不整合の解消）、`language: str = "ja"`、
  `keep_file: bool = False`、`tier: str = "both"`。
- 出力: `str`。成功時は現行どおり tier 結果（`both` は `tier1 + "\n\n" + tier2`）に
  `format_cost_report(self.costs)` を連結した文字列。例外時は
  `f"# Error\n\n分析中にエラーが発生しました: {e}"`（コストレポートを付けない）。
- 副作用: 冒頭で `self.costs = []`。文書の準備・解放は
  `prepared_document(provider, pdf_path, release=not keep_file)` を使う
  （準備は try の外＝`prepare_document` の例外は現行どおり呼び出し元へ伝播する）。

### `batch_analyze`

- 入力: `pdf_folder: str`、`output_folder: str`、`language: str = "ja"`、
  `keep_files: bool = False`、`tier: str = "both"`。
- 出力: `list[dict[str, str]]`（PDF が0件のときは **`[]`**。現行は `None` を返して
  呼び出し側の `len(results)` が落ちる潜在バグなので、strict 化に合わせて `[]` に是正する）。
- 副作用: 現行どおり `<stem>_<YYYYMMDDHHMMSS>.md` を出力し、フロントマターは
  現行のキー（`created` / `tags` / `source` / `tier1_model` / `tier2_model`）を維持。
  `provider` キーの追加は増分6。

### CLI（`paper_analyzer_improved.py`）

- 挙動は不変。変更は3点のみ:
  1. `AnthropicProvider.from_api_key(api_key)` を作って `PaperAnalyzer(provider, ...)` に渡す。
  2. `analyze_paper(Path(args.pdf_path), ...)` と `Path` で渡す。
  3. `main() -> None` の型注釈。
- `--provider` の追加・キー名の切り替え・フロントマターの `provider` は**増分6**。

## RED で書くテスト（`tests/test_analyzer.py`）

ダブルは `PaperProvider` を満たす `FakeProvider`（`prepare_document` / `complete` /
`release_document` の呼び出しを記録。`complete` は返すテキスト・トークン・コストを
コンストラクタで設定でき、任意の呼び出し回で例外を送出できる）。
プロンプトは `tmp_path` に書いたファイルを `tier1_prompt_path` / `tier2_prompt_path`
で明示的に渡す（cwd 依存の fallback を踏まない）。

1. `test_analyze_paper_both_concatenates_tier1_and_tier2_then_cost_report`
   - 入力: `complete` が順に `"T1"`, `"T2"` を返す FakeProvider、`tier="both"`。
   - 期待: 戻り値が `"T1\n\nT2"` で始まり、`format_cost_report(analyzer.costs)` と同一の
     末尾を持つ。`complete` が2回呼ばれる。
2. `test_tier1_result_is_included_in_tier2_user_text`（§✅-5 第1項）
   - 期待: 2回目の `complete` の `user_text` に1回目の戻りテキストが含まれる。
     1回目の `user_text` には含まれない。
3. `test_tier1_only_runs_single_completion`
   - 入力: `tier="tier1"`。期待: `complete` は1回のみ、戻り値は `"T1"` +コストレポート、
     `costs` は1件でその `tier` が `"Tier 1"`。
4. `test_tier2_runs_both_completions_but_returns_only_tier2`
   - 入力: `tier="tier2"`。期待: `complete` 2回、戻り値に `"T1"` を含まず `"T2"` を含む
     （Tier 1 は文脈として内部実行される現行仕様の固定）。
5. `test_each_tier_uses_its_own_model_and_system_prompt`
   - 期待: 1回目の `model` == `tier1_model` かつ `system` == tier1 プロンプト全文、
     2回目は tier2 のもの。
6. `test_document_prepared_once_and_shared_by_both_tiers`
   - 期待: `prepare_document` は1回、`complete` の `document` 引数は両回とも同一の
     `DocumentRef`（`prepare_document` の戻り値と等しい）。
7. `test_release_document_called_when_keep_file_false`（§✅-5 第3項）
   - 期待: `release_document` がちょうど1回、`prepare_document` の戻り値で呼ばれる。
8. `test_release_document_not_called_when_keep_file_true`
9. `test_release_document_called_even_when_completion_raises`（§✅-5 第3項「例外発生時でも」）
   - 入力: 1回目の `complete` が例外を送出する FakeProvider、`keep_file=False`。
   - 期待: `analyze_paper` は**例外を送出せず**、戻り値が `"# Error"` で始まり
     例外メッセージを含む（現行挙動の回帰）。かつ `release_document` が1回呼ばれる。
   - 注意: 増分3の申し送りにより、**特定の例外型（`TypeError` 等）に依存する
     テストを書かない**。ダブルは `RuntimeError("boom")` 等の汎用例外を使う。
10. `test_costs_are_reset_per_analyze_paper_call`
    - 期待: 同一 analyzer で `analyze_paper` を2回呼んでも `costs` は2件のまま
      （累積しない）。各エントリのトークン数・`cost_usd` が `CompletionResult` の値を
      そのまま引き継ぐ（`cost_usd=None` を含む）。
11. `test_unknown_cost_from_provider_is_reported_as_na`
    - 入力: `complete` が `cost_usd=None` を返す。期待: 戻り値のコストレポート行に
      `n/a` が出る（`$0.0000` と偽らない。§✅-1/2 との整合）。
12. `test_same_flow_with_swapped_provider_doubles`（§✅-5 第4項・この増分の核）
    - 2種類のダブル（A: `handle="file_abc"` のファイルID風、B: `handle="data:application/pdf;base64,..."`
      の base64 風。`release_document` は B では何もしない）を **`pytest.mark.parametrize`
      で同一のフローテストに流す**。期待: `PaperAnalyzer` のコードを変えずに、
      呼び出し回数・引数構造・戻り値の構造が両者で同一になる。
13. `test_progress_output_is_provider_neutral`
    - 期待（`capsys`）: 出力に PDF ファイル名、tier ラベル、モデル名、
      `format_cost_amount` 相当の金額表示が含まれる。かつ **`document.handle` の
      文字列が出力に現れない**（B のダブルの base64 風ハンドルで検証すると明快）。
14. `test_batch_analyze_writes_frontmatter_and_returns_entries`
    - 入力: `tmp_path` に PDF を2つ置く。期待: 出力フォルダに `<stem>_<14桁>.md` が
      2つでき、各ファイルがフロントマター（`source:` に元 PDF 名、`tier1_model:` /
      `tier2_model:` にモデル名）で始まり、その後に分析本文が続く。戻り値は要素2の
      `list[dict[str, str]]`。
15. `test_batch_analyze_returns_empty_list_when_no_pdfs`
    - 期待: `[]` を返す（`None` ではない）。`prepare_document` は呼ばれない。

## 完了条件（sprint contract）

generator / evaluator が同じ二値判定をできる基準:

1. `uv run pytest -q` が緑。`uv run mypy` が緑で、その対象に
   `opaperidian/analyzer.py` と `paper_analyzer_improved.py` の**両方**が含まれる
   （`pyproject.toml` の `files` に `paper_analyzer_improved.py` が入っている）。
2. `opaperidian/analyzer.py` に以下が**一切現れない**（`grep` で検証可能）:
   `anthropic` / `file_id` / `files.upload` / `messages.create` / `betas` /
   `claude-`（モデル名リテラル）/ `max_tokens`。
   `PaperAnalyzer.__init__` の引数に `api_key` が無い。
   import は `opaperidian.cost` / `opaperidian.provider` / 標準ライブラリのみ。
3. `PaperAnalyzer` の公開メソッドは `analyze_tier1` / `analyze_tier2` /
   `analyze_paper` / `batch_analyze` のみ（`upload_pdf` / `delete_file` /
   `list_files` は削除済み）。
4. README §✅-5 の4項目が上記テスト 1〜13 で固定されている:
   「Tier 1 の出力が Tier 2 のプロンプトに渡る」「`tier="tier1"` は Tier 1 のみ、
   `tier="both"` は両方を連結して返す」「`keep_file=False` のとき
   `release_document` が呼ばれ、例外発生時でも呼ばれる」「ダブルのプロバイダを
   差し替えるだけで、同じ分析フローが動く」。
5. 既存テスト（`tests/test_cost.py` / `test_provider.py` / `test_anthropic_provider.py`）
   に変更を加えていない。
6. CLI の外部挙動が不変: `uv run python paper_analyzer_improved.py --help` が
   増分3時点と同じオプション集合（`--provider` は**まだ無い**）を表示し、
   `--tier1-model` / `--tier2-model` の既定値が `claude-sonnet-4-6` /
   `claude-opus-4-6` のままであること。
7. 文言の回帰: プロンプト本文（`この論文をTier 1フレームワークに沿って…` 等）、
   tier ラベル `"Tier 1"` / `"Tier 2"`、エラー戻り値
   `"# Error\n\n分析中にエラーが発生しました: ..."`、フロントマターのキー集合が
   移設前と同一。

## スコープ外

- `OpenRouterProvider`（増分5）。この増分ではダブル以外の第2プロバイダを作らない。
- `--provider` フラグ、プロバイダ別の既定モデル／APIキー名のエラーメッセージ、
  フロントマターへの `provider` 追加（すべて増分6）。
- `paper_analyzer.py`（シンプル版）は据え置き（README §🧱 対象外）。
- プロンプト内容・Obsidian テンプレートの変更（README §🧱 対象外）。
- 増分3の申し送り: 応答先頭ブロックが `text` を持たない場合の `TypeError` に
  **依存するコードやテストを新設しない**。`analyze_paper` は汎用 `except Exception`
  のままで、例外型による分岐を導入しない。
- `analyze_paper` の広すぎる `except Exception`（例外を戻り文字列に変える設計）の
  見直し。現行挙動の回帰として維持する。改善が必要なら将来増分の計画で検討する。
- `prepare_document` 失敗時の扱いの変更（現行どおり呼び出し元へ伝播）。
- ログ機構（`logging` 等）の導入。`print` のままとする。

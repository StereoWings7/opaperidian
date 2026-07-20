# 増分3: AnthropicProvider（現行挙動の移設）

対象ドキュメント: `README_openrouter.md` §「AnthropicProvider」/ §「振る舞いチェック 3」/
§「増分の依存順序 3」
規約: `~/.claude/CLAUDE.md`（TDD, uv, `Any`・型アサーション禁止, strict 型注釈）

| セクション | 内容 |
|-----------|------|
| 目的 | 依存順序 3。`paper_analyzer_improved.py` に埋まっている Anthropic 固有処理（Files API アップロード / document ブロック付き messages 呼び出し / ファイル削除）を `PaperProvider` 実装として切り出し、増分4で `PaperAnalyzer` を付け替える土台を作る。README「現行実装の移設。挙動を変えない」。 |
| 対象 | `AnthropicProvider`（新規 `opaperidian/anthropic_provider.py`）/ テスト `tests/test_anthropic_provider.py`。`paper_analyzer_improved.py` は**この増分では一切変更しない**。 |
| I/O契約 | 下記「I/O契約」節 |
| RED で書くテスト | 下記「RED で書くテスト」節 |
| 完了条件 | 下記「完了条件」節 |
| 参照実装 | `paper_analyzer_improved.py` の `upload_pdf`(L53-66) / `_call_api`(L68-110) / `analyze_tier1`(L128-142) の messages 構築 / `delete_file`(L240-246)。`list_files`(L248-255) は**移設しない（削除・不採用）**。`_call_api` 内の `self.costs.append(...)` と `print` は移設しない（コスト集約は呼び出し側の責務、`cost_entry_from_completion` が既にある）。 |
| 参照 docs | 追加の docs 参照は不要（必要な Anthropic API 事実は下記「Anthropic API の前提」に転記済み）。SDK の正確な型名が必要な場合のみ、インストール済み `anthropic` パッケージの型定義を読んでよい。 |
| スコープ外 | 下記「スコープ外」節 |

## Anthropic API の前提（確認済み・再調査不要）

- Files API は beta。beta ヘッダ `files-api-2025-04-14` はアップロードと messages
  呼び出しの**両方**に必要。
- SDK の正道は `client.beta.files.upload(...)` /
  `client.beta.messages.create(..., betas=["files-api-2025-04-14"])` /
  `client.beta.files.delete(file_id)`。
- PDF は `{"type": "document", "source": {"type": "file", "file_id": ...}}` で渡す。
- 使用量は `usage.input_tokens` / `usage.output_tokens`。

### planner 判断: beta の渡し方は `betas=[...]` に揃える

現行の `client.messages.create(..., extra_headers={"anthropic-beta": ...})` から
`client.beta.messages.create(..., betas=["files-api-2025-04-14"])` に変更する。
- ワイヤ上は同一ヘッダであり、**外部から見た挙動は不変**（README の「挙動を変えない」を満たす）。
- SDK の documented な書き方であり、beta 名前空間の型（document/file source ブロック）を
  使えるため `Any` 無しの厳格型付けがしやすい。

## クライアント注入の方針（この増分の最大の設計論点）

要件: テストはネットワークを叩かない。`Any` / `cast` / `# type: ignore` を使わずに
mypy strict を通す。

方針（優先順に試すこと。どれを採ったかは docstring に記す）:

1. **狭い構造的 Protocol を SDK の呼び出し形状のまま定義する。**
   `AnthropicProvider.__init__` は「`beta.files.upload` / `beta.files.delete` /
   `beta.messages.create` を持つオブジェクト」を受け取る Protocol 型の引数を取り、
   本物の `anthropic.Anthropic` インスタンスもテストダブルも同じ口から入る。
   Protocol 側は自分が使うパラメータだけを宣言する（SDK 側の余分な既定値付き
   キーワード引数は構造的部分型の互換性を壊さない）。戻り値も Protocol
   （`id: str` を持つもの / `content` と `usage` を持つもの）で受ける。
2. 1 が mypy strict で本物の SDK と適合しない場合のみ、`anthropic.Anthropic` を
   包む**純粋な委譲だけの薄いアダプタ**を用意し、それを Protocol 実装とする。
   アダプタはロジックを持たないこと（引数をそのまま渡すだけ）。

いずれの場合も、**document ブロックの構築・`betas` の指定・max_tokens の指定は
`AnthropicProvider` の内側で行い、注入したダブルから観測可能であること**。
アダプタにリクエスト組み立てを移してテストの目を潰さないこと。

本物のクライアント生成は API キーからの生成口を1つ用意する（例: クラスメソッド等。
形は generator に委ねる）。この生成口はテストで呼ばない（ネットワークもキーも不要な
生成なら呼んでもよいが、必須ではない）。

## I/O契約

`AnthropicProvider` は `opaperidian.provider.PaperProvider` を構造的に満たす。
メソッド名・引数名は増分2で固定済みの契約に従う（変更禁止）。

- `prepare_document(pdf_path: Path) -> DocumentRef`
  - PDF をバイト列として読み、`files.upload` に
    `(pdf_path.name, <PDFのバイト内容>, "application/pdf")` の3要素タプルで渡す。
  - 戻り値 `DocumentRef(filename=pdf_path.name, handle=<アップロード応答の id>)`。
  - `handle` は Anthropic の `file_id`（不透明ハンドル契約は維持）。
  - ファイルハンドルはリークさせない（現行 `open(...)` は閉じていない。
    バイト読み込み or `with` で修正してよい＝観測可能な挙動は変わらない）。
- `complete(model: str, system: str, user_text: str, document: DocumentRef) -> CompletionResult`
  - `beta.messages.create` を**ちょうど1回**呼ぶ。渡すもの:
    - `model=model`
    - `max_tokens=8192`（現行値。定数または `__init__` の既定値として保持）
    - `system=system`
    - `betas=["files-api-2025-04-14"]`
    - `messages=[{"role": "user", "content": [ <text パート>, <document パート> ]}]`
      - text パート: `{"type": "text", "text": user_text}`
      - document パート: `{"type": "document", "source": {"type": "file", "file_id": document.handle}}`
      - **順序は text → document**（現行どおり）。
  - 戻り値 `CompletionResult`:
    - `text` = 応答の**先頭コンテンツブロックの `text`**（現行 `response.content[0].text`）
    - `input_tokens` = `usage.input_tokens` (int)
    - `output_tokens` = `usage.output_tokens` (int)
    - `cost_usd` = `opaperidian.cost.calculate_cost(model, input_tokens, output_tokens)`
      （`float | None`。未知モデルは `None` で、`0.0` と偽らない）
- `release_document(document: DocumentRef) -> None`
  - `files.delete(document.handle)` を1回呼ぶ。
  - **例外を握り潰す責務はここ**（増分2で `prepared_document` から明示的に外した）。
    delete が例外を送出しても `release_document` は例外を伝播させず正常復帰し、
    警告メッセージを標準出力に出す。メッセージには `document.handle`（file_id）を含む。
- beta 文字列 `"files-api-2025-04-14"` はモジュールレベルの名前付き定数にする
  （テストから参照できること）。

## RED で書くテスト（`tests/test_anthropic_provider.py`）

ネットワーク禁止。`anthropic.Anthropic` の実インスタンスを作らない。
PDF は `tmp_path` に書いた小さなバイト列で代用する。
テストダブルは呼び出し引数を記録するだけの素のクラス（`unittest.mock` の
`Any` 汚染を避けるため手書き推奨）。

1. `test_prepare_document_uploads_pdf_and_returns_file_id_handle`
   - 入力: `tmp_path/"paper.pdf"`（内容 `b"%PDF-1.7 fake"`）。ダブルの upload は
     `id="file_abc"` を返す。
   - 期待: 戻り値 `DocumentRef(filename="paper.pdf", handle="file_abc")`。
     upload 呼び出しは1回、渡されたタプルの filename が `"paper.pdf"`、
     media type が `"application/pdf"`、内容がファイルの実バイト列と一致。
2. `test_complete_sends_text_then_document_block`
   - 入力: `model="claude-sonnet-4-6", system="SYS", user_text="USER"`,
     `document=DocumentRef("paper.pdf", "file_abc")`。
   - 期待: `messages.create` 呼び出しが1回。`model`/`system`/`max_tokens=8192` が一致。
     `messages` は1件の user メッセージで、content が
     `[{"type":"text","text":"USER"}, {"type":"document","source":{"type":"file","file_id":"file_abc"}}]`
     と等価（順序含む）。
3. `test_complete_passes_files_api_beta`
   - 期待: `betas` に `"files-api-2025-04-14"`（モジュール定数）が含まれる。
     （＝ beta が有効化されていることを二値で固定する）
4. `test_complete_returns_text_and_usage_from_response`
   - ダブルの応答: 先頭ブロック `text="ANALYSIS"`, `usage.input_tokens=1000`,
     `usage.output_tokens=2000`。
   - 期待: `CompletionResult.text == "ANALYSIS"`, tokens がそのまま int で載る。
5. `test_complete_computes_cost_for_known_model`
   - `model="claude-sonnet-4-6"`, 1_000_000 in / 1_000_000 out。
   - 期待: `cost_usd == pytest.approx(18.0)`（3.00 + 15.00）。
     `calculate_cost` の結果と一致することを固定する。
6. `test_complete_reports_unknown_cost_for_unknown_model`
   - `model="some/unknown-model"`。
   - 期待: `cost_usd is None`（`0.0` でないこと）。
7. `test_release_document_deletes_file`
   - 期待: `files.delete` が `"file_abc"` でちょうど1回呼ばれる。
8. `test_release_document_swallows_delete_error`
   - ダブルの delete が `RuntimeError("boom")` を送出。
   - 期待: `release_document` は例外を送出せず戻る。`capsys` の stdout に
     `"file_abc"` が含まれる警告が出る。
9. `test_anthropic_provider_satisfies_paper_provider_protocol`
   - `provider: PaperProvider = AnthropicProvider(<ダブル>)` が mypy strict で通り、
     `prepared_document(provider, pdf_path)` 経由で prepare→release が走る
     （増分2の CM と組み合わさることを1本で確認）。

## 完了条件（sprint contract）

すべて二値で判定できること。

1. `uv run pytest -q` が緑（新規テスト含む全件）。
2. `uv run mypy` が緑。`Any`・`cast`・`typing.Any` の明示使用・`# type: ignore` が
   新規コードに**1つも無い**こと（grep で確認可能）。
3. 新規テストが `anthropic.Anthropic` を実体化せず、ネットワークを叩かない
   （テストファイル中に `anthropic.Anthropic(` が出現しない）。
4. README §「振る舞いチェック 3」を満たす:
   - 「`prepare_document` がアップロードを呼び、`file_id` を持つ `DocumentRef` を返す」
   - 「`complete` が `document` ブロック付きで `messages.create` を呼ぶ」
   - 「`release_document` が delete を呼ぶ」
5. README §「AnthropicProvider」の「コスト: `MODEL_PRICING` にヒットしない未知モデルは
   0.0 ではなく『不明』として扱える形」＝ テスト6が通ること。
6. `paper_analyzer_improved.py` が未変更であること（`git diff` に現れない）
   ＝ 外部から見た既存挙動は自明に不変。

## スコープ外（この増分でやらないこと）

- `PaperAnalyzer` の付け替え（増分4）。`analyze_tier1` / `analyze_tier2` /
  `analyze_paper` / `batch_analyze` / CLI は触らない。
- `OpenRouterProvider`（増分5）、`--provider` フラグ（増分6）。
- `list_files` の移設（README のプロバイダ契約に無い。再導入しない）。
- 進捗表示（`📤 Uploading` / `🤖 Calling` / `✅ Complete`）のプロバイダへの移設。
  provider が出力する標準出力は**削除失敗の警告のみ**とし、他の print は
  増分4で呼び出し側に整理する。テストは進捗出力に依存しないこと。
- コスト履歴の蓄積（`self.costs`）。provider は状態を持たず、`CostEntry` への変換は
  既存の `cost_entry_from_completion` を呼び出し側が使う。
- 入力バリデーション（PDF 不在時の独自例外、拡張子チェック、モデル名検証など）の追加。
  計画に無い例外送出は導入しない。`FileNotFoundError` 等は素通しでよい。
  （例外: 下記「計画修正1」の `TypeError` のみ、正式にスコープ内とする）
- リトライ・タイムアウト・レート制限対応。
- 先頭コンテンツブロックが text でない場合の**リカバリ処理**（フォールバック、
  複数ブロックの連結など）は将来増分。送出する例外の型のみ下記で確定する。

## 計画修正1（2026-07-20、実装後・ユーザー承認済み）

**先頭コンテンツブロックが text を持たない場合、`TypeError` を送出する。**

当初この計画は「現行踏襲」＝ 素の `response.content[0].text` が送出する
`AttributeError` を維持する意図で書かれていた。実装レビューで、generator が
`isinstance` による型絞り込みの失敗パスとして `TypeError` を送出していることが
判明した（未開示の逸脱）。evaluator は `raise AttributeError(...)` でも
mypy strict を通ることを実測で確認しており、型制約上 `TypeError` が不可避
だったわけではない。

そのうえで **`TypeError` を正式採用する**と決定した。理由:

- `AttributeError` を手で `raise` するのは不自然である（通常は属性アクセス
  失敗時に処理系が送出するもので、アプリケーションコードが明示的に送出する
  例外ではない）。
- 実際の失敗は「応答ブロックが期待した型ではない」ことであり、`TypeError` の
  方が意味的に正しい。
- スコープ外欄の「計画に無い例外送出は導入しない」の意図はスコープクリープの
  抑止であって、例外型を現行と一字一句合わせることではない。

**制約**: このパスは現行同様、テスト対象外・リカバリ処理なしのままとする。
増分4で `PaperAnalyzer` を付け替える際、例外型に依存するコードを新設しないこと。

## 既知のリスク1: Files API ベータヘッダの自動付与への依存

`prepare_document` / `release_document` は `betas` を明示的に渡さず、
`anthropic` SDK が `beta.files.upload` / `delete` の内部で
`anthropic-beta: files-api-2025-04-14` を**無条件に付与する**実装に依存している
（インストール済み版の `anthropic/resources/beta/files.py` で確認済み）。

この前提を守るテストは存在せず、注入する Protocol はヘッダの有無を観測できない。
SDK のマイナーバージョンアップでこの内部実装が変わると、**テストは緑のまま本番の
アップロードだけが失敗する**。`anthropic` を更新する際はこの箇所を確認すること。
（`beta.messages.create` 側は自動付与されないため、明示的に `betas=[FILES_API_BETA]`
を渡しており、テスト3で固定されている。）

# 増分5: OpenRouterProvider

対象ドキュメント: `README_openrouter.md`（§🏗️ OpenRouterProvider / §✅-4 / §📶-5）

> ## 計画修正（2026-07-20、実装・コミット後）
>
> この計画は「スキーマ検証」節のフォールバック規定に従い、**公式ドキュメント未照会**の
> まま実装された（当時 WebFetch が権限設定で塞がれていた）。後日 WebFetch を解放して
> 一次情報と突き合わせた結果、**エンドポイント・file パート・`plugins`・
> `choices[0].message.content` / `usage.prompt_tokens` / `usage.completion_tokens` /
> `usage.cost` はいずれも正しかった**が、2点が誤りだった:
>
> 1. **既定 PDF エンジン**: `pdf-text` は非推奨で `cloudflare-ai` に自動リダイレクト
>    される。既定を `cloudflare-ai`（無料）に変更した。エンジン未指定時の OpenRouter
>    既定は native → 非対応なら有料の `mistral-ocr`（$2/1,000ページ）なので、明示指定は
>    維持する。
> 2. **RED テスト6「usage accounting を有効化する指定が含まれる」は要求自体が誤り**
>    だった。`usage: {"include": true}` は非推奨で効果がなく、usage は常に自動で
>    全レスポンスに含まれる。当該テストは
>    `test_complete_request_omits_deprecated_usage_field`（送らないことの回帰テスト）に
>    置き換え、リクエストボディから当該フィールドを削除した。コストが取れることは
>    テスト8が引き続き固定している。
>
> なお `usage.cost` の単位は公式ドキュメント上「クレジット」表記であり、実装は
> これを `CompletionResult.cost_usd` に格納している（命名の厳密性の課題として記録）。
>
> 「スキーマ依存を2つの純関数とモジュール定数に局所化する」という決定2の設計が効き、
> **上記の修正でテストは1つも道連れに壊れなかった**。

| セクション | 内容 |
|-----------|------|
| 目的 | 依存順序 5。`PaperProvider` の OpenRouter 実装を追加し、README §✅-4「base64 の `DocumentRef` を通信せずに返す / file パートと `file-parser` プラグインを含む / `usage.cost` が `cost_usd` に反映される / `release_document` は何も呼ばない」を固定する。増分4の evaluator 申し送り（no-op release が実プロバイダで未固定）をここで回収する。 |
| 対象 | `OpenRouterProvider`（新規 `opaperidian/openrouter_provider.py`）／テスト `tests/test_openrouter_provider.py`。依存追加 `uv add httpx`。 |
| I/O契約 | 下記「I/O契約」節 |
| RED で書くテスト | 下記「RED で書くテスト」節 |
| 完了条件 | 下記「完了条件」節 |
| 参照実装 | `opaperidian/anthropic_provider.py`（クライアント注入の型付け手法 = 狭い構造的 Protocol + `@property` 宣言 + `isinstance` 絞り込み。この手法を踏襲する）／`opaperidian/provider.py`（`DocumentRef` / `CompletionResult` / `PaperProvider` / `prepared_document`）／`tests/test_anthropic_provider.py`（ダブルの書き方と粒度） |
| 参照 docs | OpenRouter 公式ドキュメント（下記「スキーマ検証」節）。プロジェクト内 docs は不要。 |
| スコープ外 | 下記「スコープ外」節 |

---

## 決定1: HTTP クライアントは httpx（選択肢B）を採る

理由:

1. `plugins` と `usage: {"include": true}` は OpenAI 標準にない拡張フィールドで、
   `openai` SDK では `extra_body` 経由になり型が緩む。CLAUDE.md の
   「`Any` 型・型アサーション禁止」と正面衝突する。
2. リクエストボディは自前の `dict[str, object]` として組めば `Any` を持ち込まずに書ける。
   レスポンスは `json() -> object` として受け、`isinstance` で絞り込む（増分3で
   `Sequence[object]` + `isinstance` を使ったのと同じ規律）。
3. 依存が軽い。`httpx` は既に `anthropic` の推移的依存として `uv.lock` に入っている。
   ただし直接 import する以上、**`uv add httpx` で直接依存に昇格させること**
   （推移的依存への暗黙の依存は禁止）。
4. `openai` SDK が持つ価値（リトライ・ストリーミング・型付きレスポンス）は、
   この増分では使わない（リトライはスコープ外、レスポンスの型は自前定義の方が厳格）。

注入は増分3と同様に **狭い構造的 Protocol** で行う。想定する口は
「`post(パス, json=ボディ) -> レスポンス`」相当の1メソッドのみで、
`httpx.Client(base_url=..., headers=...)` の実インスタンスとテストダブルの
両方が継承なしに満たせること。base_url と `Authorization` ヘッダは
クライアント側が持つ（`AnthropicProvider` が API キーを直接持たないのと同じ）。
実 `httpx.Client` が Protocol を満たすことを `uv run mypy` で確認すること。
シグネチャの詳細（引数名・戻り型の分解）は generator に委ねる。

## 決定2: スキーマ依存部分の局所化

OpenRouter の正確なフィールド名は未検証（README の警告どおり、書かれた形は
設計意図であって保証ではない）。**スキーマが間違っていても1箇所の修正で直せる**
ように、モジュール内で次の3点に閉じ込める:

- **リクエストボディを組み立てる純関数を1つ**。入力は model / system / user_text /
  DocumentRef、出力は `dict[str, object]`（そのまま JSON ボディになる）。
  file パート・`plugins`・`usage.include` の形はすべてこの関数の中だけに現れる。
- **レスポンスから `CompletionResult` を作る純関数を1つ**。入力は `object`
  （`json()` の戻り）、出力は `CompletionResult`。`choices[0].message.content` /
  `usage.prompt_tokens` / `usage.completion_tokens` / `usage.cost` の
  キー名はこの関数の中だけに現れる。
- **data URL の接頭辞・プラグイン ID・base URL はモジュール定数**にする
  （例: `"data:application/pdf;base64,"` / `"file-parser"` /
  `"https://openrouter.ai/api/v1"`）。テストは定数を import して参照し、
  文字列リテラルをテスト側に重複させない（＝スキーマ修正時にテストが道連れで
  壊れない）。

`OpenRouterProvider.complete` 自体は「ボディを組む → post する →
ステータスを見る → パースする」だけの薄い手続きに保つ。

## スキーマ検証（generator への指示）

- generator は WebFetch が使えるなら **着手前に OpenRouter 公式ドキュメントを引くこと**。
  最低限: PDF/file 入力（multimodal PDFs）、`plugins` の `file-parser`、
  usage accounting（`usage: {"include": true}` と `usage.cost`）、
  `POST /api/v1/chat/completions` のリクエスト/レスポンス。
- 公式ドキュメントと README の記述が食い違う場合は **公式ドキュメントを採用**し、
  食い違った点をモジュール docstring に「README の設計意図 → 実際のスキーマ」の
  形で1〜3行で残すこと。
- **実 API への疎通確認は行わない**。API キーを持たず、テストは一切ネットワークを
  叩かない（CLAUDE.md / README §✅ 前文）。
- ドキュメントを引く手段が無い場合は README の形を採用し、モジュール docstring に
  「未検証。修正が要る場合の変更点は上記2つの純関数と定数のみ」と明記すること。

## I/O契約

### `prepare_document(pdf_path: Path) -> DocumentRef`

- 通信しない（HTTP クライアントを一切呼ばない）。
- PDF をバイト列として読み、base64 エンコードする。
- 戻り値: `DocumentRef(filename=pdf_path.name, handle=<data URL 全体>)`。
- **`handle` の契約 = data URL 全体**（`"data:application/pdf;base64,"` +
  base64 本体）。理由: `complete` 側は `handle` をそのまま `file_data` 相当に
  渡すだけになり、media type の知識が1箇所（`prepare_document` と定数）に
  収まる。base64 本体のみを入れて `complete` 側で前置する案は採らない。
- base64 は標準 base64（`base64.b64encode`）、パディングあり、ASCII 文字列。

### `complete(model, system, user_text, document) -> CompletionResult`

- HTTP クライアントに `chat/completions` エンドポイントへの POST を **ちょうど1回**。
- ボディに含めるもの（フィールド名は公式ドキュメント優先）:
  - `model`
  - system メッセージ（`system` の内容）と user メッセージ
  - user メッセージの content に **text パート（`user_text`）と file パート
    （`document.filename` と `document.handle`）の両方**
  - `file-parser` プラグイン指定
  - usage accounting を有効化する指定
- 戻り値:
  - `text`: レスポンスの最初の choice のメッセージ本文（`str`）
  - `input_tokens` / `output_tokens`: `int`。usage が欠けている場合は `0`
  - `cost_usd`: **プロバイダが返したコストをそのまま `float` にして採用**。
    `int` で返っても `float` に正規化する。コストのフィールドが無い／`null`
    の場合は **`None`**（`0.0` と偽らない）。
    **`opaperidian.cost.calculate_cost` は呼ばない**（README §🏗️
    「`cost_usd` はプロバイダが権威を持つ」）。
- 異常系: モジュール専用の例外クラス1つ（例: `OpenRouterError`）を定義し、
  - HTTP ステータスが 2xx でない場合
  - レスポンスからテキストを取り出せない形（choices が無い等）の場合
  に送出する。メッセージにはステータスコード等の診断情報を含める。
  例外クラスの正確な名前・継承元は generator に委ねる（`Exception` 派生）。

### `release_document(document: DocumentRef) -> None`

- **no-op**。HTTP クライアントを呼ばない。例外を出さない。`None` を返す。

### 構築

- `OpenRouterProvider(client)`: 上記 Protocol を満たすクライアントを注入。
- `OpenRouterProvider.from_api_key(api_key: str)`: base_url と
  `Authorization: Bearer <api_key>` を設定した本物の `httpx.Client` を作って包む
  （`AnthropicProvider.from_api_key` と対称）。**環境変数は読まない**
  （`OPENROUTER_API_KEY` の読み取りとエラーメッセージは増分6の CLI 配線の責務）。

## RED で書くテスト

`tests/test_openrouter_provider.py`。HTTP クライアントダブルは post の
呼び出し（パス・ボディ）を記録し、あらかじめ与えたレスポンスダブルを返す。
レスポンスダブルはステータスコードと `json()` の戻り値を持つ。

1. `test_prepare_document_encodes_pdf_as_base64_data_url`
   - tmp_path の PDF バイト列 → `DocumentRef.filename == "paper.pdf"`、
     `handle` が data URL 接頭辞（モジュール定数）で始まり、残りを
     base64 デコードすると**元のバイト列と一致**する。
2. `test_prepare_document_makes_no_http_call`
   - `prepare_document` 後、クライアントダブルの記録が空。
3. `test_complete_posts_once_to_chat_completions_with_model_and_system`
   - post 回数がちょうど1、宛先が chat/completions（定数で照合）、
     ボディに指定 model、system テキストがボディのどこかに含まれる。
4. `test_complete_request_contains_text_part_and_file_part`
   - ボディ（を JSON 直列化した文字列でもよいが、可能なら構造で）に
     `user_text` を持つ text パートと、`document.filename` および
     `document.handle`（data URL 全体）を持つ file パートの両方が含まれる。
5. `test_complete_request_includes_file_parser_plugin`
   - ボディにプラグイン ID 定数が含まれる。
6. `test_complete_request_enables_usage_accounting`
   - ボディに usage accounting を有効化する指定が含まれる。
7. `test_complete_returns_text_and_token_usage`
   - レスポンスダブル（text="ANALYSIS", prompt 1000 / completion 2000）→
     `text == "ANALYSIS"` / `input_tokens == 1000` / `output_tokens == 2000`。
8. `test_complete_uses_provider_reported_cost`
   - レスポンスの cost が `0.0123` → `cost_usd == pytest.approx(0.0123)`。
   - **モデル名は `MODEL_PRICING` に存在するもの（例 `claude-sonnet-4-6`）を
     使い、なおトークン数から計算した値ではなくレスポンスの値になることを
     確認する**（`calculate_cost` を使っていないことの behaviour 的な固定）。
   - cost が `int`（例 `1`）で返っても `float` の `1.0` として扱われる
     （同テスト内 or parametrize）。
9. `test_complete_reports_unknown_cost_when_response_has_no_cost`
   - cost フィールドが無いレスポンス → `cost_usd is None`（`0.0` ではない）。
     トークン数は正しく取れている。
10. `test_complete_raises_on_error_status`
    - ステータス 401（または 429）→ 専用例外が送出され、メッセージに
      ステータスコードが含まれる。
11. `test_complete_raises_on_malformed_response`
    - `choices` が空／欠落したレスポンス → 専用例外（`KeyError` や
      `IndexError` が素通しされない）。
12. `test_release_document_is_noop`
    - `release_document` 呼び出し後、クライアントダブルの記録が空で、
      戻り値が `None`、例外が出ない。
13. `test_release_document_does_not_raise_for_arbitrary_handle`
    - 空文字や `prepare_document` 由来でない handle でも例外を出さない。
14. `test_openrouter_provider_satisfies_paper_provider_protocol`
    - `provider: PaperProvider = OpenRouterProvider(...)` と注釈して
      `prepared_document(provider, pdf_path)` で1回 `complete` するフローを回し、
      **post 回数がちょうど1**（＝準備でも解放でも通信していない）ことを確認。

## 完了条件（sprint contract）

すべて二値で判定できること。

- [ ] `uv run pytest -q` が緑（既存テストを含む全件）。
- [ ] `uv run mypy` が緑。`Any`・`cast`・`# type: ignore` を新規に導入していない。
- [ ] `httpx` が `uv add` で `pyproject.toml` の直接依存に入っており、`uv.lock` が同期している。
- [ ] `prepare_document` は「PDF を読み、base64 の `DocumentRef` を返す（通信しない）」
      （README §✅-4）。テスト1・2で確認。
- [ ] `complete` のリクエストに「file パートと `file-parser` プラグインが含まれる」
      （README §✅-4）。テスト4・5で確認。
- [ ] 「`usage.cost` が `CompletionResult.cost_usd` に反映される」（README §✅-4）。
      テスト8で確認。コスト不明時は `None`（テスト9）。
- [ ] `release_document` は「何も呼ばない（例外も出さない）」（README §✅-4）。
      テスト12・13・14で確認。
- [ ] `opaperidian/openrouter_provider.py` が `opaperidian.cost.calculate_cost` を
      import していない。
- [ ] テストは1回もネットワークを叩かない（実 `httpx.Client` でリクエストを発行しない）。
- [ ] スキーマ依存箇所が「リクエスト組み立て純関数 / レスポンス解析純関数 / モジュール定数」
      に閉じており、モジュール docstring にスキーマの出所（公式ドキュメント参照済み／未検証）
      が記されている。

## スコープ外

- **CLI 配線**（`--provider openrouter`、`OPENROUTER_API_KEY` の読み取りと
  キー名入りエラーメッセージ、プロバイダ別デフォルトモデル、フロントマターの
  `provider`）。すべて増分6。この増分では環境変数を一切読まない。
- リトライ／バックオフ／タイムアウト設定、ストリーミング、`HTTP-Referer`・
  `X-Title` などの任意ヘッダ。
- `PaperAnalyzer` / `paper_analyzer_improved.py` の変更（この増分では触らない）。
- `plugins` の PDF エンジン選択をユーザーに露出すること（既定1つに固定。
  設定可能化は必要が生じた増分で）。
- OpenRouter モデルの価格テーブル化（`MODEL_PRICING` に OpenRouter モデルを
  追加しない。コストは常に API 由来）。
- 複数コンテンツブロック・非テキストブロックの合成（増分3と同じく先頭 choice の
  テキストのみ）。

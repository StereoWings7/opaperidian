# README_openrouter.md — OpenRouter モデル対応

> **ステータス: 2026-07-20 に完了。** 現在の使い方は [README.md](README.md) を
> 参照してください。実装との差分（本ドキュメント執筆時点からの後知恵の変更）は
> 各モジュールの docstring が正です（例:
> `opaperidian/openrouter_provider.py`）。

`paper_analyzer_improved.py`（2-tier版）を、Anthropic 直叩き固定から
**プロバイダ差し替え可能**な構造に変え、OpenRouter 経由の任意モデルを
Tier 1 / Tier 2 に指定できるようにする。

## 🎯 ゴール

```bash
# 現状どおり（Anthropic 直、デフォルト）
uv run python paper_analyzer_improved.py paper.pdf

# OpenRouter 経由
uv run python paper_analyzer_improved.py paper.pdf \
  --provider openrouter \
  --tier1-model google/gemini-3-pro \
  --tier2-model anthropic/claude-opus-4.6
```

## 🧱 スコープ

- **対象**: `paper_analyzer_improved.py`（2-tier版）のみ。
- **対象外**: `paper_analyzer.py`（シンプル版）は Anthropic 専用のまま据え置く。
- **対象外**: Obsidian テンプレート／プロンプト内容の変更。

## 🏗️ 設計方針

### プロバイダ抽象（`PaperProvider`）

`PaperAnalyzer` は「PDFを渡してテキストとトークン使用量を返すもの」としか
会話しない。Anthropic 固有の Files API も OpenRouter 固有の base64 も、
プロバイダ実装の内側に閉じ込める。

想定インターフェース（Protocol / ABC）:

| メソッド | 責務 |
|---|---|
| `prepare_document(pdf_path) -> DocumentRef` | PDF を「以降のリクエストで参照できる形」にする |
| `complete(model, system, user_text, document) -> CompletionResult` | 1回の生成。テキストと使用量・コストを返す |
| `release_document(document)` | 後始末（Anthropic はファイル削除、OpenRouter は no-op） |

- `DocumentRef`: プロバイダ内部表現を包む値オブジェクト（Anthropic は `file_id`、
  OpenRouter は `filename` + base64 データ）。
- `CompletionResult`: `text` / `input_tokens` / `output_tokens` / `cost_usd`。
  `cost_usd` は「プロバイダが権威を持つ」— OpenRouter は API が返す実コスト、
  Anthropic は既存の `MODEL_PRICING` テーブルから算出。

### AnthropicProvider

現行実装の移設。挙動を変えない。

- `prepare_document`: `client.beta.files.upload`（`anthropic-beta: files-api-2025-04-14`）
- `complete`: `client.messages.create` + `{"type":"document","source":{"type":"file","file_id":...}}`
- `release_document`: `client.beta.files.delete`
- コスト: `MODEL_PRICING` にヒットしない未知モデルは 0.0 ではなく
  **「不明」として扱える形**にする（コスト表で `n/a` 表示できること）。

### OpenRouterProvider

OpenAI 互換 `chat/completions`（`https://openrouter.ai/api/v1`）を使う。

- `prepare_document`: PDF を読んで base64 化するだけ（アップロードなし）。
- `complete`: メッセージに
  - `{"type": "text", "text": ...}`
  - `{"type": "file", "file": {"filename": ..., "file_data": "data:application/pdf;base64,..."}}`
  を並べ、リクエストに `plugins: [{"id": "file-parser", "pdf": {"engine": ...}}]` を付ける。
- 使用量: `usage.prompt_tokens` / `usage.completion_tokens`。コストは
  `usage: {"include": true}` で返る `usage.cost`（USD）を採用する。
- `release_document`: no-op。
- APIキー: `OPENROUTER_API_KEY`。

> ⚠️ 実装時に OpenRouter 公式ドキュメントで
> file パート・`plugins`・`usage.include` の正確なスキーマを確認すること。
> ここに書いた形は設計意図であって、フィールド名の保証ではない。

### CLI

- `--provider anthropic|openrouter`（デフォルト `anthropic`）を追加。
- `--tier1-model` / `--tier2-model` のデフォルトはプロバイダ依存にする
  （anthropic: 現行どおり `claude-sonnet-4-6` / `claude-opus-4-6`）。
- APIキー未設定時のエラーメッセージは、選択したプロバイダのキー名を出す。
- 出力 Markdown のフロントマターに `provider` を追加する。

## ✅ 振る舞いチェック（受け入れ基準）

TDD の RED はすべて**ネットワークを叩かないダブル**で書く。
`anthropic` / `openai`（または `httpx`）クライアントは注入・差し替え可能にする。

1. **コスト計算**
   - Anthropic の既知モデルは `MODEL_PRICING` どおりに USD 換算される。
   - **未知モデルはコスト不明として扱われ、$0.0000 と偽らない**。
   - OpenRouter はプロバイダ由来のコストがそのままレポートに載る。
2. **コストレポート整形**
   - 複数 Tier のコストが表になり、合計行が出る（既存挙動を回帰テストで固定）。
   - コスト不明の行は `n/a` になり、合計は既知分のみで計算される。
3. **AnthropicProvider**
   - `prepare_document` がアップロードを呼び、`file_id` を持つ `DocumentRef` を返す。
   - `complete` が `document` ブロック付きで `messages.create` を呼ぶ。
   - `release_document` が delete を呼ぶ。
4. **OpenRouterProvider**
   - `prepare_document` が PDF を読み、base64 の `DocumentRef` を返す（通信しない）。
   - `complete` のリクエストに file パートと `file-parser` プラグインが含まれる。
   - `usage.cost` が `CompletionResult.cost_usd` に反映される。
   - `release_document` は何も呼ばない（例外も出さない）。
5. **PaperAnalyzer（プロバイダ非依存）**
   - Tier 1 の出力が Tier 2 のプロンプトに渡る。
   - `tier="tier1"` は Tier 1 のみ、`tier="both"` は両方を連結して返す。
   - `keep_file=False` のとき `release_document` が呼ばれ、
     **例外発生時でも呼ばれる**。
   - ダブルのプロバイダを差し替えるだけで、同じ分析フローが動く
     （＝ Anthropic 固有の語彙が `PaperAnalyzer` に残っていない）。
6. **CLI**
   - `--provider openrouter` で OpenRouterProvider が構築される。
   - 対応するキーが無いときに、そのキー名を含むエラーで終了する。

## 🧪 テスト基盤（初回増分で整える）

- `uv add --dev pytest mypy` — 現状 dev 依存なし。
- `tests/` を新設。`uv run pytest -q` / `uv run mypy` が緑になること。
- 型注釈は厳格。`any` 型・型アサーションは使わない。

## 📶 増分の依存順序（planner 向け）

1. ✅ **テスト基盤 + コスト計算の切り出し**（`MODEL_PRICING` / `calculate_cost` /
   `format_cost_report` を回帰テストで固定し、「コスト不明」概念を導入）
2. ✅ **`PaperProvider` 抽象と `DocumentRef` / `CompletionResult` の導入**
3. ✅ **`AnthropicProvider`**（現行挙動の移設。ここまでで外部挙動は不変）
4. ✅ **`PaperAnalyzer` をプロバイダ経由に付け替え**（Anthropic 固有語彙の除去）
5. ✅ **`OpenRouterProvider`**
6. ✅ **CLI 配線**（`--provider`、プロバイダ別デフォルトモデル・キー名、フロントマター）
   + **`batch_analyze` の失敗報告の是正**（下記「積み残し A-2」）
7. ✅ **README.md 更新** + **計画ファイルの版管理**（下記「積み残し A-1」）

### 積み残し（2026-07-20 に棚卸し・対応増分を確定）

**A-1 → 増分7 ✅完了**: `.gitignore` が `.claude/` を丸ごと無視しているため、
`.claude/plans/` にある各増分の計画ファイルが**版管理されていない**。
そこには「なぜその例外型を選んだか」「スキーマ検証でどの要求が誤りと判明したか」
「PDF エンジンの選定根拠と課金」など、**コードからは復元できない意思決定の記録**が
入っている。無視対象を `.claude/settings*.json` 等に絞り、計画ファイルは追跡する
（または `docs/decisions/` へ移す）。

**A-2 → 増分6 ✅完了**: `analyze_paper` は例外を握り潰して
`"# Error\n\n分析中にエラーが発生しました: ..."` という**文字列を返す**。
`batch_analyze` はそれをそのまま `.md` に書き出し、`status: "success"` として
記録し、末尾に「Batch analysis complete」と表示する。つまり**全件 API エラーでも
「N件成功」と報告され、エラー文だけの成果物が生成される**。移設前からの挙動で
増分4では「現行踏襲」として意図的に維持したが、増分6で OpenRouter が実行経路に
乗ると踏みやすくなるため、ここで是正する。

その他の既知リスク（対応は将来増分／記録のみ）:

- Anthropic SDK が Files API のベータヘッダを内部で自動付与する前提に依存しており、
  それを守るテストが無い（SDK 更新で**テストは緑のまま本番だけ壊れうる**）。
- 応答の先頭コンテンツブロックが `text` を持たない場合 `TypeError`。リカバリなし。
- `MODEL_PRICING` は旧世代モデルのみ。新しいモデル名を指定するとコストは `n/a`
  になる（`$0.0000` と偽らない設計なので害はないが、コスト表の価値は落ちる）。
- 実 API への疎通実績がまだ無い。スキーマは公式ドキュメントで検証済みだが、
  全テストはダブルに対して緑であることに留意。
- `paper_analyzer.py`（シンプル版）と `main.py` は Anthropic 専用のまま（対象外）。

各増分は単体で `pytest` / `mypy` 緑を保つ。1〜4 は外部から見た挙動を
変えない（＝既存の Anthropic 実行が壊れないことがそのまま回帰テスト）。

# 📄 Opaperidian

> **O**bsidian **Pa**per **Peri**odic **An**alyzer

Anthropic Claude（Files API）または OpenRouter 経由の任意モデルを選んで使える、
Obsidian連携対応の科学論文PDF分析ツールです。

## 🎯 目的

- **論文読解の効率化**: PDFから構造化された分析結果を自動生成
- **Obsidianワークフロー統合**: 研究ノートと分析結果の seamless な連携
- **日本語対応**: 英語論文の日本語要約・分析をサポート
- **カスタマイズ可能**: システムプロンプトによる分析観点の調整

## 🛠️ 技術スタック

### Core
- **Python 3.12+**: メインプログラミング言語
- **マルチプロバイダ対応**: Anthropic Claude（Files API）と OpenRouter（`chat/completions`
  経由の任意モデル）を `--provider` で切り替え可能（2-tier版のみ。詳細は後述）
- **uv**: 高速パッケージ管理・実行環境

### Dependencies（`pyproject.toml` を正とする）
- `anthropic`: Anthropic Claude API client（Files API）
- `httpx`: OpenRouter への HTTPリクエスト
- `python-dotenv`: 環境変数（`.env`）管理

### Dev Dependencies
- `pytest`: テスト
- `mypy`: 型検査（strict）

### Integration
- **Obsidian**: メインUIプラットフォーム
- **DataViewJS**: ボタンインターフェース
- **Node.js child_process**: Python実行ブリッジ

## 🚀 セットアップ

### 1. 環境準備
```bash
# リポジトリクローン
git clone <repository-url>
cd opaperidian

# 依存関係インストール
uv sync
```

### 2. API設定
```bash
# .envファイル作成（.env.exampleは存在しない場合があります）
# 必要なのは「使うプロバイダのキーだけ」です。両方書く必要はありません。

# Anthropicを使う場合（--provider anthropic、デフォルト）
echo "ANTHROPIC_API_KEY=your_api_key_here" > .env

# OpenRouterだけを使う場合（--provider openrouter）はこちらだけでよい
echo "OPENROUTER_API_KEY=your_api_key_here" > .env
```

必要なキーは `--provider` オプション（`anthropic` | `openrouter`、
デフォルト `anthropic`）で決まり、**選んだ側のキーだけが要求されます**。
両方を切り替えて使いたい場合は、`.env` に2行とも書いておけば構いません。
`paper_analyzer.py`（シンプル版）は常に Anthropic のみを使うため
`ANTHROPIC_API_KEY` だけで動作し、`--provider` オプション自体がありません。

### 3. システムプロンプト確認
```bash
# プロンプトファイルの確認（重要：分析品質に直結）
ls prompts/system_prompt.md

# 2-tier分析用プロンプト（paper_analyzer_improved.py使用時）
ls prompts/system_prompt_tier1.md
ls prompts/system_prompt_tier2.md
```

## 💫 使い方

### CLI実行

#### `paper_analyzer.py`（シンプル版・Anthropic専用）
常に Anthropic を使用します。`--provider` オプションはありません。
```bash
# 単一論文分析
uv run python paper_analyzer.py path/to/paper.pdf --language ja

# バッチ処理
uv run python paper_analyzer.py dummy.pdf --batch /path/to/pdf_folder --output /path/to/output
```

#### `paper_analyzer_improved.py`（2-tier版・プロバイダ選択対応）
```bash
# 単一論文分析（Tier 1 + Tier 2、Anthropicがデフォルト）
uv run python paper_analyzer_improved.py path/to/paper.pdf --language ja

# Tier 1のみ（Sonnet、高速・低コスト）
uv run python paper_analyzer_improved.py path/to/paper.pdf --tier tier1

# Tier 2のみ（Opus、深い分析）
uv run python paper_analyzer_improved.py path/to/paper.pdf --tier tier2

# モデルを指定して実行（Anthropic）
uv run python paper_analyzer_improved.py path/to/paper.pdf \
  --tier1-model claude-sonnet-4-6 \
  --tier2-model claude-opus-4-6

# OpenRouter経由（既定モデルを持たないため --tier1-model / --tier2-model が必須）
uv run python paper_analyzer_improved.py path/to/paper.pdf \
  --provider openrouter \
  --tier1-model anthropic/claude-sonnet-4.6 \
  --tier2-model google/gemini-3-pro

# バッチ処理
uv run python paper_analyzer_improved.py dummy.pdf \
  --batch /path/to/pdf_folder \
  --output /path/to/output \
  --tier both
```

> **OpenRouterに既定モデルが無い理由**: OpenRouterのモデルカタログは随時
> 入れ替わり、こちらで固定した slug がいつ無効になるか制御できません。加えて
> 課金は選択したモデルに従って外部で発生するため、誰もレビューしていない
> 既定モデルで黙って課金されるより、明示を要求する方が安全と判断しています
> （`--tier1-model` / `--tier2-model` を省略するとエラー終了します）。
> モデル slug は OpenRouter 形式（`vendor/model-name`。例:
> `anthropic/claude-sonnet-4.6`, `google/gemini-3-pro`）で指定します。上記は
> 例示であり、実際に利用可能な slug は [OpenRouterのモデル一覧](https://openrouter.ai/models)
> で確認してください。

### Obsidian統合
1. **テンプレート利用**: [obsidian_note_template.md](obsidian_note_template.md)をコピーして新しいノートを作成
2. **PDFリンク設定**: `Full Text PDF`リンクに実際のPDFパスを設定
3. **workingDir調整**: テンプレート内のパス（`/Users/chika/codes/work/opaperidian`）を環境に合わせて変更
4. **分析実行**: 「📄 この論文を分析」ボタンをクリック
5. **結果確認**: 分析結果がノート末尾に自動追加、自動スクロール

#### 完成ノート例：
```markdown
---
title: Yang et al. 2023 - ML for EHR Phenotyping
tags: [paper, analysis, machine-learning]
---

### 文献の PDF
[Full Text PDF](file:///Users/you/Zotero/Yang_2023.pdf)

<!-- DataViewJSボタンが自動で論文を分析 -->
```

## 🎛️ カスタマイズ

### システムプロンプト編集

#### シンプル版
[prompts/system_prompt.md](prompts/system_prompt.md)を編集して分析観点を調整：
- 重点分析領域の指定
- アウトプット形式の変更
- 専門分野特有の質問項目追加

**注意**: プロンプトファイルが見つからない場合、フォールバック用のミニマルプロンプトが使用されます。

#### 2-tier版
- [prompts/system_prompt_tier1.md](prompts/system_prompt_tier1.md): Tier 1（骨格把握）用プロンプト
- [prompts/system_prompt_tier2.md](prompts/system_prompt_tier2.md): Tier 2（深い方法論的分析）用プロンプト

**注意**: 2-tierプロンプトはどちらも必須です。見つからない場合はエラーになります。プロバイダに関わらず共通です。

### Obsidianテンプレート調整
[obsidian_note_template.md](obsidian_note_template.md)内の`workingDir`パスを環境に合わせて変更してください。

### コマンドオプション

#### 共通
- `--language ja|en`: 出力言語選択
- `--keep-file`: アップロードしたファイルを保持する。Anthropicでは Files API 上の
  ファイルを保持する動作です。OpenRouterではPDFをアップロードしないため
  no-op（何も起きません）。
- `--batch <folder>` / `--output <folder>`: フォルダ内のPDFを一括分析

#### シンプル版（`paper_analyzer.py`）— Anthropic専用、`--provider`は無い
- `--system-prompt`: カスタムプロンプトファイル指定

#### 2-tier版（`paper_analyzer_improved.py`）
- `--provider anthropic|openrouter`: 使用するプロバイダ（デフォルト: `anthropic`）
- `--tier tier1|tier2|both`: 実行するTier（デフォルト: `both`）
- `--tier1-model` / `--tier2-model`: Tier 1 / Tier 2 で使用するモデル。
  デフォルトは**プロバイダ依存**です。`anthropic`は`claude-sonnet-4-6` /
  `claude-opus-4-6`が既定。`openrouter`には既定モデルが無く、明示必須です。
- `--tier1-prompt` / `--tier2-prompt`: Tier 1 / Tier 2用カスタムプロンプトファイル指定

### コスト追跡
`paper_analyzer_improved.py`は分析結果末尾にAPIコストレポートを自動出力します：

| Tier | Model | Input tokens | Output tokens | Cost (USD) |
|------|-------|-------------|--------------|------------|
| Tier 1 | `claude-sonnet-4-6` | ... | ... | $x.xxxx |
| Tier 2 | `claude-opus-4-6` | ... | ... | $x.xxxx |
| **合計** | | | | **$x.xxxx** |

単価表（`opaperidian/cost.py` `MODEL_PRICING`）に無いモデルのコストは
`$0.0000`ではなく`n/a`と表示され、合計は既知コストの行のみで計算されます
（コストが不明なだけであり、`$0`と偽ることはありません）。

OpenRouter経由の場合はコストの算出方法が異なります。`MODEL_PRICING`は使わず、
OpenRouter APIがレスポンスで返す実コスト（`usage.cost`。OpenRouter公式
ドキュメント上の単位は「クレジット」）をそのまま`Cost (USD)`欄に表示します。

### バッチ処理の挙動（2-tier版）
- 1本の論文の分析に失敗しても、他の論文の処理は継続されます。
- 失敗した論文は`.md`を書き出さず、バッチサマリに`Succeeded` / `Failed`の
  件数が表示されます。
- **1件でも失敗した場合、コマンドの終了コードは`1`になります**
  （全件成功時は`0`）。CI等で失敗を検知する場合はこの終了コードを見てください。

### OpenRouterのPDFエンジン
OpenRouter経由の場合、PDFはOpenRouterの`file-parser`プラグインでテキスト化
されます。エンジンは無料の`cloudflare-ai`固定で、CLIから変更できません
（`opaperidian/openrouter_provider.py` `DEFAULT_PDF_ENGINE`）。これは、
エンジンを明示しない場合の既定が有料寄りのフォールバック（`mistral-ocr`等）
になり得るため、黙って有料側に落ちて意図せず課金されることを避ける設計です。
**有料エンジンの課金はこのツールのコストレポートには現れません。**

### 実API疎通について
全テストはネットワークを叩かないダブル（テスト用の代替実装）に対して緑です。
そのうえで、**OpenRouter経由の実行は2026-07-20に実APIで動作を確認済み**です
（`--provider openrouter` + `--tier1-model` / `--tier2-model` 明示）。
一方、リファクタリング後のAnthropic直接経路（`--provider anthropic`）は
実APIでの再確認をまだ行っていません。設計判断の詳細は
[README_openrouter.md](README_openrouter.md)を参照してください。

## 🔮 拡張案

### 短期的改善
- **📊 可視化機能**: 図表の説明文自動生成
- **🔗 引用解析**: 参考文献の関連性マッピング
- **📝 要約レベル選択**: 詳細度調整可能なサマリー
- **🏷️ 自動タグ生成**: 研究分野・手法による自動分類

### 中期的発展
- **🌐 Web UI**: ブラウザベースの分析インターフェース
- **🔄 Zotero連携**: メタデータ自動取得
- **📚 論文データベース**: 分析済み論文の検索・管理
- **🤝 協働機能**: チーム内での分析結果共有

### 長期的構想
- **🧠 知識グラフ**: 論文間の概念的関連性ネットワーク
- **📈 トレンド分析**: 研究分野の時系列変化追跡
- **💡 仮説生成**: 論文内容からの研究課題提案
- **🎯 パーソナライズ**: 研究者の興味に応じた分析カスタマイズ

## 📁 プロジェクト構造

```
opaperidian/
├── opaperidian/                 # コアパッケージ（プロバイダ非依存の分析ロジック）
│   ├── cli.py                   # CLI配線: --provider・APIキー名・既定モデル解決
│   ├── analyzer.py              # PaperAnalyzer: プロンプト読込・tier合成・コスト集計
│   ├── provider.py              # PaperProvider抽象と値オブジェクト（DocumentRef等）
│   ├── anthropic_provider.py    # Anthropic Files API 実装
│   ├── openrouter_provider.py   # OpenRouter chat/completions 実装
│   └── cost.py                  # モデル単価表とコストレポート整形
├── paper_analyzer.py            # シンプル版: メインロジック + CLI（Anthropic専用）
├── paper_analyzer_improved.py   # 2-tier版の薄いエントリポイント（実体は opaperidian/cli.py）
├── main.py                      # 予備エントリポイント
├── prompts/
│   ├── system_prompt.md         # シンプル版用プロンプト
│   ├── system_prompt_tier1.md   # 2-tier版 Tier 1（骨格把握）プロンプト
│   └── system_prompt_tier2.md   # 2-tier版 Tier 2（深い分析）プロンプト
├── tests/                       # pytest によるテスト一式（ネットワークを叩かない）
├── papers/                      # サンプルPDF置き場
├── obsidian_note_template.md    # Obsidianノートテンプレート
├── README_openrouter.md         # OpenRouter対応の設計記録（完了済み・作業ログとして保存）
├── .claude/plans/                # 各増分の実装計画（設計判断の記録。版管理対象）
├── pyproject.toml               # プロジェクト設定
├── .env                         # 環境変数
└── README.md                    # このファイル
```

## 🤝 Contributing

1. Fork & Clone
2. Feature branch作成
3. `uv run pytest -q` と `uv run mypy` が緑であることを確認（TDD前提。
   `Any`型・型アサーションは使いません）
4. コミット & Push
5. Pull Request作成

設計判断の記録（なぜその抽象を選んだか、却下した選択肢、既知のリスクなど）は
[`.claude/plans/`](.claude/plans/)配下の各増分の計画ファイルと
[README_openrouter.md](README_openrouter.md)にあります。

## 📜 License

MIT License

---

**🚀 Happy Research!** 📚✨

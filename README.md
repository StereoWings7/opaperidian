# 📄 Opaperidian

> **O**bsidian **Pa**per **Peri**odic **An**alyzer

ClaudeのFiles APIを活用した、Obsidian連携対応の科学論文PDF分析ツールです。

## 🎯 目的

- **論文読解の効率化**: PDFから構造化された分析結果を自動生成
- **Obsidianワークフロー統合**: 研究ノートと分析結果の seamless な連携
- **日本語対応**: 英語論文の日本語要約・分析をサポート
- **カスタマイズ可能**: システムプロンプトによる分析観点の調整

## 🛠️ 技術スタック

### Core
- **Python 3.12+**: メインプログラミング言語
- **Anthropic Claude**: Files APIによるPDF解析とテキスト生成
- **uv**: 高速パッケージ管理・実行環境

### Dependencies
- `anthropic`: Claude API client
- `python-dotenv`: 環境変数管理
- `pathlib`: ファイル操作
- `datetime`: タイムスタンプ生成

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
echo "ANTHROPIC_API_KEY=your_api_key_here" > .env
```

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

#### `paper_analyzer.py`（シンプル版）
```bash
# 単一論文分析
uv run python paper_analyzer.py path/to/paper.pdf --language ja

# バッチ処理
uv run python paper_analyzer.py dummy.pdf --batch /path/to/pdf_folder --output /path/to/output
```

#### `paper_analyzer_improved.py`（2-tier版）
```bash
# 単一論文分析（Tier 1 + Tier 2）
uv run python paper_analyzer_improved.py path/to/paper.pdf --language ja

# Tier 1のみ（Sonnet、高速・低コスト）
uv run python paper_analyzer_improved.py path/to/paper.pdf --tier tier1

# Tier 2のみ（Opus、深い分析）
uv run python paper_analyzer_improved.py path/to/paper.pdf --tier tier2

# モデルを指定して実行
uv run python paper_analyzer_improved.py path/to/paper.pdf \
  --tier1-model claude-sonnet-4-6 \
  --tier2-model claude-opus-4-6

# バッチ処理
uv run python paper_analyzer_improved.py dummy.pdf \
  --batch /path/to/pdf_folder \
  --output /path/to/output \
  --tier both
```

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

**注意**: 2-tierプロンプトはどちらも必須です。見つからない場合はエラーになります。

### Obsidianテンプレート調整
[obsidian_note_template.md](obsidian_note_template.md)内の`workingDir`パスを環境に合わせて変更してください。

### コマンドオプション

#### 共通
- `--language ja|en`: 出力言語選択
- `--keep-file`: Files API上のファイル保持

#### シンプル版（`paper_analyzer.py`）
- `--system-prompt`: カスタムプロンプトファイル指定

#### 2-tier版（`paper_analyzer_improved.py`）
- `--tier tier1|tier2|both`: 実行するTier（デフォルト: `both`）
- `--tier1-model`: Tier 1で使用するモデル（デフォルト: `claude-sonnet-4-6`）
- `--tier2-model`: Tier 2で使用するモデル（デフォルト: `claude-opus-4-6`）
- `--tier1-prompt`: Tier 1用カスタムプロンプトファイル指定
- `--tier2-prompt`: Tier 2用カスタムプロンプトファイル指定

### コスト追跡
`paper_analyzer_improved.py`は分析結果末尾にAPIコストレポートを自動出力します：

| Tier | Model | Input tokens | Output tokens | Cost (USD) |
|------|-------|-------------|--------------|------------|
| Tier 1 | `claude-sonnet-4-6` | ... | ... | $x.xxxx |
| Tier 2 | `claude-opus-4-6` | ... | ... | $x.xxxx |
| **合計** | | | | **$x.xxxx** |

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
├── paper_analyzer.py           # シンプル版: メインロジック + CLI
├── paper_analyzer_improved.py  # 2-tier版: Sonnet→Opus + コスト追跡
├── main.py                     # 予備エントリポイント
├── prompts/
│   ├── system_prompt.md        # シンプル版用プロンプト
│   ├── system_prompt_tier1.md  # 2-tier版 Tier 1（骨格把握）プロンプト
│   └── system_prompt_tier2.md  # 2-tier版 Tier 2（深い分析）プロンプト
├── papers/                     # サンプルPDF置き場
├── obsidian_note_template.md   # Obsidianノートテンプレート
├── pyproject.toml              # プロジェクト設定
├── .env                        # 環境変数
└── README.md                   # このファイル
```

## 🤝 Contributing

1. Fork & Clone
2. Feature branch作成
3. コミット & Push
4. Pull Request作成

## 📜 License

MIT License

---

**🚀 Happy Research!** 📚✨

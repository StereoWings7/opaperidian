import anthropic
from pathlib import Path
from datetime import datetime


# --- Pricing (USD per million tokens, standard context ≤200K) ---
MODEL_PRICING = {
    "claude-opus-4-6": {"input": 5.00, "output": 25.00},
    "claude-opus-4-5": {"input": 5.00, "output": 25.00},
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "claude-sonnet-4-5-20250929": {"input": 3.00, "output": 15.00},
    "claude-sonnet-4-20250514": {"input": 3.00, "output": 15.00},
    "claude-haiku-4-5-20251001": {"input": 1.00, "output": 5.00},
}


def calculate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """トークン数からコストを計算する（USD）"""
    pricing = MODEL_PRICING.get(model, {"input": 0.0, "output": 0.0})
    return (input_tokens * pricing["input"] + output_tokens * pricing["output"]) / 1_000_000


def format_cost_report(costs: list[dict]) -> str:
    """コストレポートをMarkdown形式で生成する"""
    lines = [
        "",
        "---",
        "",
        "## API利用コスト",
        "",
        "| Tier | Model | Input tokens | Output tokens | Cost (USD) |",
        "|------|-------|-------------|--------------|------------|",
    ]
    total = 0.0
    for c in costs:
        cost = c["cost"]
        total += cost
        lines.append(
            f"| {c['tier']} | `{c['model']}` | "
            f"{c['input_tokens']:,} | {c['output_tokens']:,} | ${cost:.4f} |"
        )
    lines.append(f"| **合計** | | | | **${total:.4f}** |")
    return "\n".join(lines)


class PaperAnalyzer:
    def __init__(
        self,
        api_key: str,
        tier1_prompt_path: str | None = None,
        tier2_prompt_path: str | None = None,
        tier1_model: str = "claude-sonnet-4-6",
        tier2_model: str = "claude-opus-4-6",
    ):
        """
        初期化

        Args:
            api_key: Anthropic APIキー
            tier1_prompt_path: Tier 1用システムプロンプトファイルのパス
            tier2_prompt_path: Tier 2用システムプロンプトファイルのパス
            tier1_model: Tier 1で使用するモデル（デフォルト: claude-sonnet-4-6）
            tier2_model: Tier 2で使用するモデル（デフォルト: claude-opus-4-6）
        """
        self.client = anthropic.Anthropic(api_key=api_key)
        self.tier1_model = tier1_model
        self.tier2_model = tier2_model
        self.costs: list[dict] = []

        # システムプロンプトの読み込み
        self.tier1_prompt = self._load_prompt(tier1_prompt_path, "prompts/system_prompt_tier1.md")
        self.tier2_prompt = self._load_prompt(tier2_prompt_path, "prompts/system_prompt_tier2.md")

    def _load_prompt(self, path: str | None, fallback: str) -> str:
        """プロンプトファイルを読み込む"""
        target = path or fallback
        try:
            with open(target, "r", encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            raise FileNotFoundError(
                f"システムプロンプトが見つかりません: {target}\n"
                "prompts/ ディレクトリに system_prompt_tier1.md と system_prompt_tier2.md を配置してください。"
            )

    def upload_pdf(self, pdf_path: str) -> str:
        """
        PDFをFiles APIにアップロード

        Returns:
            str: file_id
        """
        print(f"📤 Uploading: {Path(pdf_path).name}")
        file_response = self.client.beta.files.upload(
            file=(Path(pdf_path).name, open(pdf_path, "rb"), "application/pdf")
        )
        file_id = file_response.id
        print(f"✅ Uploaded with ID: {file_id}")
        return file_id

    def _call_api(self, model: str, system: str, messages: list, tier_label: str) -> str:
        """
        API呼び出しの共通処理（コスト追跡付き）

        Args:
            model: モデル名
            system: システムプロンプト
            messages: メッセージリスト
            tier_label: コスト追跡用のラベル

        Returns:
            str: レスポンステキスト
        """
        print(f"🤖 [{tier_label}] Calling {model}...")

        response = self.client.messages.create(
            model=model,
            max_tokens=8192,
            system=system,
            extra_headers={
                    "anthropic-beta": "files-api-2025-04-14"
                },
            messages=messages,
        )

        # コスト追跡
        usage = response.usage
        cost = calculate_cost(model, usage.input_tokens, usage.output_tokens)
        self.costs.append({
            "tier": tier_label,
            "model": model,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost": cost,
        })
        print(
            f"✅ [{tier_label}] Complete — "
            f"{usage.input_tokens:,} in / {usage.output_tokens:,} out — ${cost:.4f}"
        )

        return response.content[0].text

    def analyze_tier1(self, file_id: str, language: str = "ja") -> str:
        """
        Tier 1分析（骨格把握）— Sonnet 4.6

        Args:
            file_id: Files APIから取得したfile_id
            language: 出力言語 ("ja" or "en")

        Returns:
            str: Tier 1分析結果（Markdown形式）
        """
        lang_instruction = {
            "ja": "日本語で分析してください。",
            "en": "Analyze in English.",
        }

        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": f"この論文をTier 1フレームワークに沿って分析し、Markdown形式で出力してください。{lang_instruction[language]}",
                    },
                    {
                        "type": "document",
                        "source": {"type": "file", "file_id": file_id},
                    },
                ],
            }
        ]

        return self._call_api(self.tier1_model, self.tier1_prompt, messages, "Tier 1")

    def analyze_tier2(self, file_id: str, tier1_result: str, language: str = "ja") -> str:
        """
        Tier 2分析（深い理解）— Opus 4.6

        Tier 1の結果と論文本文の両方を入力として、深い方法論的分析を行う。

        Args:
            file_id: Files APIから取得したfile_id
            tier1_result: Tier 1分析の結果
            language: 出力言語

        Returns:
            str: Tier 2分析結果（Markdown形式）
        """
        lang_instruction = {
            "ja": "日本語で分析してください。",
            "en": "Analyze in English.",
        }

        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            f"以下はこの論文のTier 1分析結果です。これを踏まえ、Tier 2フレームワークに沿って"
                            f"深い方法論的分析をMarkdown形式で出力してください。{lang_instruction[language]}\n\n"
                            f"---\n\n## Tier 1分析結果\n\n{tier1_result}"
                        ),
                    },
                    {
                        "type": "document",
                        "source": {"type": "file", "file_id": file_id},
                    },
                ],
            }
        ]

        return self._call_api(self.tier2_model, self.tier2_prompt, messages, "Tier 2")

    def analyze_paper(
        self,
        pdf_path: str,
        language: str = "ja",
        keep_file: bool = False,
        tier: str = "both",
    ) -> str:
        """
        PDFをアップロード→分析の一連の処理

        Args:
            pdf_path: PDFファイルのパス
            language: 出力言語
            keep_file: ファイルを保持するか
            tier: "tier1", "tier2", "both" のいずれか

        Returns:
            str: 分析結果（Markdown形式、コストレポート付き）
        """
        print(f"📄 Processing: {Path(pdf_path).name}")
        self.costs = []  # コストをリセット

        # ファイルをアップロード
        file_id = self.upload_pdf(pdf_path)

        try:
            # Tier 1 分析
            tier1_result = self.analyze_tier1(file_id, language)

            if tier == "tier1":
                result = tier1_result
            elif tier == "tier2":
                # Tier 2のみの場合でもTier 1を内部的に実行する（文脈として必要）
                tier2_result = self.analyze_tier2(file_id, tier1_result, language)
                result = tier2_result
            else:
                # both: Tier 1 + Tier 2 を結合
                tier2_result = self.analyze_tier2(file_id, tier1_result, language)
                result = tier1_result + "\n\n" + tier2_result

            # コストレポートを追加
            result += format_cost_report(self.costs)

            return result

        except Exception as e:
            print(f"❌ Error: {e}")
            return f"# Error\n\n分析中にエラーが発生しました: {str(e)}"

        finally:
            if not keep_file:
                self.delete_file(file_id)

    def delete_file(self, file_id: str):
        """アップロードしたファイルを削除"""
        try:
            self.client.beta.files.delete(file_id)
            print(f"🗑️  Deleted file: {file_id}")
        except Exception as e:
            print(f"⚠️  Failed to delete file {file_id}: {e}")

    def list_files(self):
        """アップロード済みファイルの一覧を取得"""
        try:
            files = self.client.beta.files.list()
            return files.data
        except Exception as e:
            print(f"❌ Error listing files: {e}")
            return []

    def batch_analyze(
        self,
        pdf_folder: str,
        output_folder: str,
        language: str = "ja",
        keep_files: bool = False,
        tier: str = "both",
    ):
        """
        フォルダ内の全PDF論文を一括分析

        Args:
            pdf_folder: PDFが格納されたフォルダパス
            output_folder: 分析結果の出力先
            language: 出力言語
            keep_files: ファイルを保持するか
            tier: "tier1", "tier2", "both"
        """
        output_path = Path(output_folder)
        output_path.mkdir(parents=True, exist_ok=True)

        pdf_files = list(Path(pdf_folder).glob("*.pdf"))
        total = len(pdf_files)

        if total == 0:
            print(f"⚠️  No PDF files found in {pdf_folder}")
            return

        print(f"\n📚 Found {total} papers to analyze\n")

        results = []
        total_costs = []

        for i, pdf_file in enumerate(pdf_files, 1):
            print(f"\n[{i}/{total}] Processing: {pdf_file.name}")
            print("=" * 60)

            analysis = self.analyze_paper(
                pdf_file, language=language, keep_file=keep_files, tier=tier
            )
            total_costs.extend(self.costs)

            # ファイル名とメタデータ
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            output_filename = f"{pdf_file.stem}_{timestamp}.md"
            output_filepath = output_path / output_filename

            # フロントマター
            frontmatter = f"""---
created: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
tags: [paper, analysis]
source: {pdf_file.name}
tier1_model: {self.tier1_model}
tier2_model: {self.tier2_model}
---

"""
            with open(output_filepath, "w", encoding="utf-8") as f:
                f.write(frontmatter)
                f.write(analysis)

            print(f"💾 Saved: {output_filepath.name}\n")
            results.append({
                "pdf": pdf_file.name,
                "output": output_filename,
                "status": "success",
            })

        # バッチサマリー
        total_cost = sum(c["cost"] for c in total_costs)
        print("\n" + "=" * 60)
        print(f"✨ Batch analysis complete!")
        print(f"   Total: {total} papers")
        print(f"   Output: {output_folder}")
        print(f"   Total cost: ${total_cost:.4f}")
        print("=" * 60)

        return results


def main():
    """コマンドライン実行用のメイン関数"""
    import argparse
    import os
    import sys

    from dotenv import load_dotenv

    parser = argparse.ArgumentParser(
        description="科学論文PDF分析ツール（2-tier: Sonnet + Opus）"
    )
    parser.add_argument("pdf_path", help="分析するPDFファイルのパス")
    parser.add_argument(
        "--language", default="ja", choices=["ja", "en"], help="出力言語 (デフォルト: ja)"
    )
    parser.add_argument(
        "--keep-file", action="store_true", help="アップロードしたファイルを保持する"
    )
    parser.add_argument("--tier1-prompt", help="Tier 1システムプロンプトファイルのパス")
    parser.add_argument("--tier2-prompt", help="Tier 2システムプロンプトファイルのパス")
    parser.add_argument(
        "--tier1-model",
        default="claude-sonnet-4-6",
        help="Tier 1モデル (デフォルト: claude-sonnet-4-6)",
    )
    parser.add_argument(
        "--tier2-model",
        default="claude-opus-4-6",
        help="Tier 2モデル (デフォルト: claude-opus-4-6)",
    )
    parser.add_argument(
        "--tier",
        default="both",
        choices=["tier1", "tier2", "both"],
        help="実行するTier (デフォルト: both)",
    )
    parser.add_argument("--batch", help="バッチ処理: PDFフォルダのパス")
    parser.add_argument("--output", help="バッチ処理時の出力フォルダ")

    args = parser.parse_args()

    load_dotenv()
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY environment variable not set", file=sys.stderr)
        sys.exit(1)

    try:
        analyzer = PaperAnalyzer(
            api_key=api_key,
            tier1_prompt_path=args.tier1_prompt,
            tier2_prompt_path=args.tier2_prompt,
            tier1_model=args.tier1_model,
            tier2_model=args.tier2_model,
        )

        if args.batch:
            if not args.output:
                print("ERROR: --output is required for batch processing", file=sys.stderr)
                sys.exit(1)

            print(f"🚀 Starting batch analysis...")
            print(f"   Tier 1: {args.tier1_model}")
            print(f"   Tier 2: {args.tier2_model}")
            results = analyzer.batch_analyze(
                args.batch,
                args.output,
                language=args.language,
                keep_files=args.keep_file,
                tier=args.tier,
            )
            print(f"\n✨ Batch processing completed: {len(results)} papers processed")

        else:
            print(f"🚀 Tier 1: {args.tier1_model} / Tier 2: {args.tier2_model}")
            analysis = analyzer.analyze_paper(
                args.pdf_path,
                language=args.language,
                keep_file=args.keep_file,
                tier=args.tier,
            )
            print(analysis)

    except Exception as e:
        print(f"ERROR: {str(e)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

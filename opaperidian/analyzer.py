"""プロバイダ非依存の論文分析オーケストレーション。

``paper_analyzer_improved.py`` に埋まっていた ``PaperAnalyzer`` の移設。
PDF のアップロード／API 呼び出し／削除といったプロバイダ固有の処理は
``PaperProvider`` 実装（``AnthropicProvider`` 等）に委譲し、ここでは
プロンプトの読み込み、tier の合成順序、``CostEntry`` の蓄積、
コストレポートの連結、進捗表示のみを担当する。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from opaperidian.cost import CostEntry, format_cost_amount, format_cost_report
from opaperidian.provider import (
    DocumentRef,
    PaperProvider,
    cost_entry_from_completion,
    prepared_document,
)


@dataclass(frozen=True)
class BatchResultEntry:
    """``batch_analyze`` の1論文分の結果。

    成否は ``error is None`` で判定する（``status`` 文字列は使わない）。
    """

    pdf: str
    output: str | None
    error: str | None


class PaperAnalyzer:
    def __init__(
        self,
        provider: PaperProvider,
        *,
        tier1_model: str,
        tier2_model: str,
        provider_name: str,
        tier1_prompt_path: str | None = None,
        tier2_prompt_path: str | None = None,
    ) -> None:
        """
        初期化

        Args:
            provider: 論文分析に使うプロバイダ
            tier1_model: Tier 1で使用するモデル
            tier2_model: Tier 2で使用するモデル
            provider_name: フロントマターの ``provider:`` 行に出すプロバイダ名
            tier1_prompt_path: Tier 1用システムプロンプトファイルのパス
            tier2_prompt_path: Tier 2用システムプロンプトファイルのパス
        """
        self._provider = provider
        self.tier1_model = tier1_model
        self.tier2_model = tier2_model
        self.provider_name = provider_name
        self.costs: list[CostEntry] = []

        # システムプロンプトの読み込み
        self.tier1_prompt = self._load_prompt(
            tier1_prompt_path, "prompts/system_prompt_tier1.md"
        )
        self.tier2_prompt = self._load_prompt(
            tier2_prompt_path, "prompts/system_prompt_tier2.md"
        )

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

    def analyze_tier1(self, document: DocumentRef, language: str = "ja") -> str:
        """
        Tier 1分析（骨格把握）

        Args:
            document: 準備済みの文書参照
            language: 出力言語 ("ja" or "en")

        Returns:
            str: Tier 1分析結果（Markdown形式）
        """
        lang_instruction = {
            "ja": "日本語で分析してください。",
            "en": "Analyze in English.",
        }

        user_text = (
            f"この論文をTier 1フレームワークに沿って分析し、"
            f"Markdown形式で出力してください。{lang_instruction[language]}"
        )

        print(f"🤖 [Tier 1] Calling {self.tier1_model}...")
        result = self._provider.complete(
            model=self.tier1_model,
            system=self.tier1_prompt,
            user_text=user_text,
            document=document,
        )
        self.costs.append(cost_entry_from_completion("Tier 1", self.tier1_model, result))
        print(
            f"✅ [Tier 1] Complete — "
            f"{result.input_tokens:,} in / {result.output_tokens:,} out — "
            f"{format_cost_amount(result.cost_usd)}"
        )

        return result.text

    def analyze_tier2(
        self, document: DocumentRef, tier1_result: str, language: str = "ja"
    ) -> str:
        """
        Tier 2分析（深い理解）

        Tier 1の結果と論文本文の両方を入力として、深い方法論的分析を行う。

        Args:
            document: 準備済みの文書参照
            tier1_result: Tier 1分析の結果
            language: 出力言語

        Returns:
            str: Tier 2分析結果（Markdown形式）
        """
        lang_instruction = {
            "ja": "日本語で分析してください。",
            "en": "Analyze in English.",
        }

        user_text = (
            f"以下はこの論文のTier 1分析結果です。これを踏まえ、Tier 2フレームワークに沿って"
            f"深い方法論的分析をMarkdown形式で出力してください。{lang_instruction[language]}\n\n"
            f"---\n\n## Tier 1分析結果\n\n{tier1_result}"
        )

        print(f"🤖 [Tier 2] Calling {self.tier2_model}...")
        result = self._provider.complete(
            model=self.tier2_model,
            system=self.tier2_prompt,
            user_text=user_text,
            document=document,
        )
        self.costs.append(cost_entry_from_completion("Tier 2", self.tier2_model, result))
        print(
            f"✅ [Tier 2] Complete — "
            f"{result.input_tokens:,} in / {result.output_tokens:,} out — "
            f"{format_cost_amount(result.cost_usd)}"
        )

        return result.text

    def analyze_paper(
        self,
        pdf_path: Path,
        language: str = "ja",
        keep_file: bool = False,
        tier: str = "both",
    ) -> str:
        """
        文書を準備→分析の一連の処理

        Args:
            pdf_path: PDFファイルのパス
            language: 出力言語
            keep_file: 文書を保持するか
            tier: "tier1", "tier2", "both" のいずれか

        Returns:
            str: 分析結果（Markdown形式、コストレポート付き）
        """
        print(f"📄 Processing: {pdf_path.name}")
        self.costs = []  # コストをリセット

        with prepared_document(
            self._provider, pdf_path, release=not keep_file
        ) as document:
            # Tier 1 分析
            tier1_result = self.analyze_tier1(document, language)

            if tier == "tier1":
                result = tier1_result
            elif tier == "tier2":
                # Tier 2のみの場合でもTier 1を内部的に実行する（文脈として必要）
                tier2_result = self.analyze_tier2(document, tier1_result, language)
                result = tier2_result
            else:
                # both: Tier 1 + Tier 2 を結合
                tier2_result = self.analyze_tier2(document, tier1_result, language)
                result = tier1_result + "\n\n" + tier2_result

            # コストレポートを追加
            result += format_cost_report(self.costs)

            return result

    def batch_analyze(
        self,
        pdf_folder: str,
        output_folder: str,
        language: str = "ja",
        keep_files: bool = False,
        tier: str = "both",
    ) -> list[BatchResultEntry]:
        """
        フォルダ内の全PDF論文を一括分析

        1本の論文が失敗しても他の論文の分析は継続する。失敗した論文は
        ``.md`` を書き出さず、``BatchResultEntry.error`` に例外メッセージを
        入れて返す（成功と偽らない。A-2 是正）。

        Args:
            pdf_folder: PDFが格納されたフォルダパス
            output_folder: 分析結果の出力先
            language: 出力言語
            keep_files: 文書を保持するか
            tier: "tier1", "tier2", "both"
        """
        output_path = Path(output_folder)
        output_path.mkdir(parents=True, exist_ok=True)

        pdf_files = list(Path(pdf_folder).glob("*.pdf"))
        total = len(pdf_files)

        if total == 0:
            print(f"⚠️  No PDF files found in {pdf_folder}")
            return []

        print(f"\n📚 Found {total} papers to analyze\n")

        results: list[BatchResultEntry] = []
        total_costs: list[CostEntry] = []

        for i, pdf_file in enumerate(pdf_files, 1):
            print(f"\n[{i}/{total}] Processing: {pdf_file.name}")
            print("=" * 60)

            try:
                analysis = self.analyze_paper(
                    pdf_file, language=language, keep_file=keep_files, tier=tier
                )
            except Exception as e:
                total_costs.extend(self.costs)
                print(f"❌ Error: {e}")
                results.append(
                    BatchResultEntry(pdf=pdf_file.name, output=None, error=str(e))
                )
                continue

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
provider: {self.provider_name}
tier1_model: {self.tier1_model}
tier2_model: {self.tier2_model}
---

"""
            with open(output_filepath, "w", encoding="utf-8") as f:
                f.write(frontmatter)
                f.write(analysis)

            print(f"💾 Saved: {output_filepath.name}\n")
            results.append(
                BatchResultEntry(pdf=pdf_file.name, output=output_filename, error=None)
            )

        # バッチサマリー（既知コストのみ合算。失敗した論文の既発生コストも含む）
        succeeded = sum(1 for entry in results if entry.error is None)
        failed = sum(1 for entry in results if entry.error is not None)
        total_cost = sum(c.cost_usd for c in total_costs if c.cost_usd is not None)
        print("\n" + "=" * 60)
        if failed == 0:
            print("✨ Batch analysis complete!")
        else:
            print("⚠️  Batch analysis finished with failures.")
        print(f"   Total: {total} papers")
        print(f"   Succeeded: {succeeded}")
        print(f"   Failed: {failed}")
        print(f"   Output: {output_folder}")
        print(f"   Total cost: ${total_cost:.4f}")
        print("=" * 60)

        return results

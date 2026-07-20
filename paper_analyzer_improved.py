from pathlib import Path

from opaperidian.analyzer import PaperAnalyzer
from opaperidian.anthropic_provider import AnthropicProvider


def main() -> None:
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
        provider = AnthropicProvider.from_api_key(api_key)
        analyzer = PaperAnalyzer(
            provider,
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
                Path(args.pdf_path),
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

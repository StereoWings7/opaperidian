"""コマンドライン配線（``--provider``・キー名・既定モデル・フロントマター）。

``paper_analyzer_improved.py`` に埋まっていた argparse / 環境変数読み取り /
例外処理のロジックをここへ移設した。加えて、プロバイダ選択
（``--provider anthropic|openrouter``）を新設し、選択したプロバイダに応じて
APIキーの環境変数名・既定モデルを解決する。

## 既定モデルの方針

``anthropic`` は現行どおり ``claude-sonnet-4-6`` / ``claude-opus-4-6`` を
既定値として持つ。``openrouter`` には既定モデルを**置かない**（明示必須）。
OpenRouter のモデル slug は catalogue 側で随時入れ替わり、こちらで固定した
slug がいつ無効になるか制御できない上、課金は選択したモデルに従って
外部で発生するため、誰もレビューしていない既定モデルで黙って課金される
より明示を要求する方が安全という判断による
（``.claude/plans/20260720-cli-wiring-and-batch-failure-reporting.md`` で
確定済み）。
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Mapping, Sequence

from dotenv import load_dotenv

from opaperidian.analyzer import PaperAnalyzer
from opaperidian.anthropic_provider import AnthropicProvider
from opaperidian.openrouter_provider import OpenRouterProvider
from opaperidian.provider import PaperProvider

#: プロバイダ名 → APIキーの環境変数名。``--provider`` の choices もここから導出する。
PROVIDER_API_KEY_ENV: Mapping[str, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}

#: プロバイダ名 → 既定モデル (tier1, tier2)。``openrouter`` は明示必須のため含めない。
PROVIDER_DEFAULT_MODELS: Mapping[str, tuple[str, str]] = {
    "anthropic": ("claude-sonnet-4-6", "claude-opus-4-6"),
}


class ConfigurationError(Exception):
    """CLI の設定不備（APIキー未設定・モデル未指定など）を表す。

    送出されると CLI は ``stderr`` に ``ERROR: {メッセージ}`` を出して
    終了コード 1 で終わる。
    """


def build_parser() -> argparse.ArgumentParser:
    """引数パーサを組み立てる。

    現行 ``paper_analyzer_improved.py`` の引数定義をそのまま移し、
    ``--provider`` を追加した。``--tier1-model`` / ``--tier2-model`` の
    既定値は ``None`` にし、``resolve_models`` でプロバイダに応じて解決する。
    """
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
        default=None,
        help="Tier 1モデル (デフォルト: プロバイダ依存。openrouterは明示必須)",
    )
    parser.add_argument(
        "--tier2-model",
        default=None,
        help="Tier 2モデル (デフォルト: プロバイダ依存。openrouterは明示必須)",
    )
    parser.add_argument(
        "--tier",
        default="both",
        choices=["tier1", "tier2", "both"],
        help="実行するTier (デフォルト: both)",
    )
    parser.add_argument("--batch", help="バッチ処理: PDFフォルダのパス")
    parser.add_argument("--output", help="バッチ処理時の出力フォルダ")
    parser.add_argument(
        "--provider",
        default="anthropic",
        choices=sorted(PROVIDER_API_KEY_ENV),
        help="使用するプロバイダ (デフォルト: anthropic)",
    )
    return parser


def resolve_models(
    provider: str, tier1_model: str | None, tier2_model: str | None
) -> tuple[str, str]:
    """明示指定を優先しつつ、プロバイダの既定モデルで穴埋めする純関数。

    明示指定があれば常にそれを優先する。既定モデルを持たないプロバイダ
    （``openrouter``）で ``None`` が残った場合は ``ConfigurationError``
    （メッセージに ``--tier1-model`` / ``--tier2-model`` と当該プロバイダ名を含む）。
    """
    defaults = PROVIDER_DEFAULT_MODELS.get(provider)
    resolved_tier1 = tier1_model if tier1_model is not None else (
        defaults[0] if defaults is not None else None
    )
    resolved_tier2 = tier2_model if tier2_model is not None else (
        defaults[1] if defaults is not None else None
    )
    if resolved_tier1 is None or resolved_tier2 is None:
        raise ConfigurationError(
            f"provider={provider} には既定モデルがありません。"
            "--tier1-model と --tier2-model を明示的に指定してください。"
        )
    return resolved_tier1, resolved_tier2


def build_provider(provider: str, env: Mapping[str, str]) -> PaperProvider:
    """プロバイダ名と環境から ``PaperProvider`` を構築する。

    ``os.environ`` を直接読まない（呼び出し側が ``env`` として渡す）。
    キー未設定または空文字なら ``ConfigurationError``
    （メッセージに当該プロバイダの環境変数名を含む）。
    """
    env_var = PROVIDER_API_KEY_ENV[provider]
    api_key = env.get(env_var)
    if not api_key:
        raise ConfigurationError(
            f"{env_var} environment variable not set"
        )
    if provider == "openrouter":
        return OpenRouterProvider.from_api_key(api_key)
    return AnthropicProvider.from_api_key(api_key)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI エントリポイント。終了コードを返す（``sys.exit`` は呼ばない）。"""
    parser = build_parser()
    args = parser.parse_args(argv)

    load_dotenv()

    try:
        tier1_model, tier2_model = resolve_models(
            args.provider, args.tier1_model, args.tier2_model
        )
        provider = build_provider(args.provider, os.environ)
        analyzer = PaperAnalyzer(
            provider,
            tier1_prompt_path=args.tier1_prompt,
            tier2_prompt_path=args.tier2_prompt,
            tier1_model=tier1_model,
            tier2_model=tier2_model,
            provider_name=args.provider,
        )

        if args.batch:
            if not args.output:
                raise ConfigurationError(
                    "--output is required for batch processing"
                )

            print("🚀 Starting batch analysis...")
            print(f"   Tier 1: {tier1_model}")
            print(f"   Tier 2: {tier2_model}")
            results = analyzer.batch_analyze(
                args.batch,
                args.output,
                language=args.language,
                keep_files=args.keep_file,
                tier=args.tier,
            )
            failed = sum(1 for entry in results if entry.error is not None)
            total = len(results)
            if failed > 0:
                print(
                    f"\n⚠️  Batch processing finished with failures: "
                    f"{failed}/{total} papers failed"
                )
            else:
                print(f"\n✨ Batch processing completed: {total} papers processed")
            return 1 if failed > 0 else 0

        print(f"🚀 Tier 1: {tier1_model} / Tier 2: {tier2_model}")
        analysis = analyzer.analyze_paper(
            Path(args.pdf_path),
            language=args.language,
            keep_file=args.keep_file,
            tier=args.tier,
        )
        print(analysis)
        return 0

    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

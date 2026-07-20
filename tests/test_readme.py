"""``README.md`` と実装側の定義の機械的な整合テスト。

README.md の文章そのものは検証しない（レビュー対象であってテスト対象では
ない）。ここで固定するのは「CLI オプションが README に載っているか」
「プロバイダごとの APIキー環境変数名が README に載っているか」の2点のみ。
方向は実装 → README の片方向。``paper_analyzer.py`` シンプル版の
``--system-prompt`` 等、README にしか登場しないオプションは検証しない。
"""

from __future__ import annotations

from pathlib import Path

from opaperidian import cli

README_PATH = Path(__file__).resolve().parent.parent / "README.md"


def _readme_text() -> str:
    return README_PATH.read_text(encoding="utf-8")


def _long_options(parser_help: str) -> list[str]:
    options: list[str] = []
    for token in parser_help.replace(",", " ").split():
        if token.startswith("--") and token != "--help":
            options.append(token)
    return sorted(set(options))


def test_readme_documents_every_cli_option() -> None:
    help_text = cli.build_parser().format_help()
    readme_text = _readme_text()

    missing = [
        option for option in _long_options(help_text) if option not in readme_text
    ]

    assert missing == []


def test_readme_documents_every_provider_api_key_env() -> None:
    readme_text = _readme_text()

    missing = [
        env_var
        for env_var in cli.PROVIDER_API_KEY_ENV.values()
        if env_var not in readme_text
    ]

    assert missing == []

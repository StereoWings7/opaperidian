"""``opaperidian.cli`` の振る舞いテスト。

ネットワークを一切叩かない。実クライアント（``AnthropicProvider`` /
``OpenRouterProvider``）の構築確認は ``isinstance`` にとどめ、実際の分析
フローは ``cli.build_provider`` を monkeypatch でダブルに差し替えて検証する。
開発者の実 ``.env`` の影響を避けるため、``cli.load_dotenv`` を無効化した上で
``monkeypatch.chdir(tmp_path)`` を併用する。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

import pytest

from opaperidian import cli
from opaperidian.anthropic_provider import AnthropicProvider
from opaperidian.openrouter_provider import OpenRouterProvider
from opaperidian.provider import CompletionResult, DocumentRef, PaperProvider


@dataclass
class FakeProvider:
    """ネットワークを叩かない ``PaperProvider`` ダブル。"""

    fail: bool = False
    released: list[DocumentRef] = field(default_factory=list)

    def prepare_document(self, pdf_path: Path) -> DocumentRef:
        return DocumentRef(filename=pdf_path.name, handle="fake-handle")

    def complete(
        self, model: str, system: str, user_text: str, document: DocumentRef
    ) -> CompletionResult:
        if self.fail:
            raise RuntimeError("boom")
        return CompletionResult(
            text="ok", input_tokens=1, output_tokens=1, cost_usd=0.0
        )

    def release_document(self, document: DocumentRef) -> None:
        self.released.append(document)


@pytest.fixture(autouse=True)
def _no_real_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """実 ``.env`` を読ませない。開発者の環境に依存させないための保険。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "load_dotenv", lambda *args, **kwargs: None)


def _prompt_args(tmp_path: Path) -> list[str]:
    tier1_prompt = tmp_path / "tier1_prompt.md"
    tier2_prompt = tmp_path / "tier2_prompt.md"
    tier1_prompt.write_text("TIER1 PROMPT", encoding="utf-8")
    tier2_prompt.write_text("TIER2 PROMPT", encoding="utf-8")
    return [
        "--tier1-prompt",
        str(tier1_prompt),
        "--tier2-prompt",
        str(tier2_prompt),
    ]


def test_default_provider_is_anthropic() -> None:
    parser = cli.build_parser()
    args = parser.parse_args(["paper.pdf"])

    assert args.provider == "anthropic"


def test_anthropic_default_models_unchanged() -> None:
    assert cli.resolve_models("anthropic", None, None) == (
        "claude-sonnet-4-6",
        "claude-opus-4-6",
    )


def test_explicit_models_override_defaults() -> None:
    assert cli.resolve_models("anthropic", "m1", "m2") == ("m1", "m2")


def test_openrouter_requires_explicit_models() -> None:
    with pytest.raises(cli.ConfigurationError, match="--tier1-model"):
        cli.resolve_models("openrouter", None, None)

    with pytest.raises(cli.ConfigurationError):
        cli.resolve_models("openrouter", "m1", None)

    with pytest.raises(cli.ConfigurationError):
        cli.resolve_models("openrouter", None, "m2")


def test_openrouter_provider_is_built_for_provider_flag() -> None:
    provider: PaperProvider = cli.build_provider(
        "openrouter", {"OPENROUTER_API_KEY": "key"}
    )

    assert isinstance(provider, OpenRouterProvider)


def test_anthropic_provider_is_built_for_provider_flag() -> None:
    provider: PaperProvider = cli.build_provider(
        "anthropic", {"ANTHROPIC_API_KEY": "key"}
    )

    assert isinstance(provider, AnthropicProvider)


def test_missing_key_message_names_the_selected_provider_key() -> None:
    empty: Mapping[str, str] = {}

    with pytest.raises(cli.ConfigurationError) as excinfo_anthropic:
        cli.build_provider("anthropic", empty)
    assert "ANTHROPIC_API_KEY" in str(excinfo_anthropic.value)
    assert "OPENROUTER_API_KEY" not in str(excinfo_anthropic.value)

    with pytest.raises(cli.ConfigurationError) as excinfo_openrouter:
        cli.build_provider("openrouter", empty)
    assert "OPENROUTER_API_KEY" in str(excinfo_openrouter.value)
    assert "ANTHROPIC_API_KEY" not in str(excinfo_openrouter.value)


def test_main_returns_1_and_prints_key_name_when_key_missing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"fake-pdf")

    exit_code = cli.main([str(pdf_path)])

    assert exit_code == 1
    captured = capsys.readouterr()
    assert "ANTHROPIC_API_KEY" in captured.err


def test_main_returns_1_when_batch_without_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(
        cli, "build_provider", lambda provider, env: FakeProvider()
    )
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()

    argv = [
        str(tmp_path / "dummy.pdf"),
        "--batch",
        str(pdf_folder),
        *_prompt_args(tmp_path),
    ]
    exit_code = cli.main(argv)

    assert exit_code == 1
    captured = capsys.readouterr()
    assert "--output" in captured.err


def test_main_returns_1_when_any_paper_fails_in_batch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(
        cli, "build_provider", lambda provider, env: FakeProvider(fail=True)
    )
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf")
    output_folder = tmp_path / "out"

    argv = [
        str(tmp_path / "dummy.pdf"),
        "--batch",
        str(pdf_folder),
        "--output",
        str(output_folder),
        *_prompt_args(tmp_path),
    ]
    exit_code = cli.main(argv)

    assert exit_code == 1


def test_main_returns_0_when_batch_all_succeed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(
        cli, "build_provider", lambda provider, env: FakeProvider()
    )
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf")
    output_folder = tmp_path / "out"

    argv = [
        str(tmp_path / "dummy.pdf"),
        "--batch",
        str(pdf_folder),
        "--output",
        str(output_folder),
        *_prompt_args(tmp_path),
    ]
    exit_code = cli.main(argv)

    assert exit_code == 0


def test_main_returns_1_when_single_run_raises(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(
        cli, "build_provider", lambda provider, env: FakeProvider(fail=True)
    )
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"fake-pdf")

    argv = [str(pdf_path), *_prompt_args(tmp_path)]
    exit_code = cli.main(argv)

    assert exit_code == 1


def test_batch_failure_tail_line_is_not_celebratory(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(
        cli, "build_provider", lambda provider, env: FakeProvider(fail=True)
    )
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf")
    (pdf_folder / "paper2.pdf").write_bytes(b"fake-pdf")
    output_folder = tmp_path / "out"

    argv = [
        str(tmp_path / "dummy.pdf"),
        "--batch",
        str(pdf_folder),
        "--output",
        str(output_folder),
        *_prompt_args(tmp_path),
    ]
    exit_code = cli.main(argv)

    assert exit_code == 1
    captured = capsys.readouterr()
    non_empty_lines = [line for line in captured.out.splitlines() if line.strip()]
    tail_line = non_empty_lines[-1]
    assert not tail_line.startswith("✨")
    assert "2" in tail_line


def test_batch_success_tail_line_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(
        cli, "build_provider", lambda provider, env: FakeProvider()
    )
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf")
    output_folder = tmp_path / "out"

    argv = [
        str(tmp_path / "dummy.pdf"),
        "--batch",
        str(pdf_folder),
        "--output",
        str(output_folder),
        *_prompt_args(tmp_path),
    ]
    exit_code = cli.main(argv)

    assert exit_code == 0
    captured = capsys.readouterr()
    non_empty_lines = [line for line in captured.out.splitlines() if line.strip()]
    tail_line = non_empty_lines[-1]
    assert tail_line.startswith("✨")
    assert "1" in tail_line


def test_main_returns_0_when_single_run_succeeds(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(
        cli, "build_provider", lambda provider, env: FakeProvider()
    )
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"fake-pdf")

    argv = [str(pdf_path), *_prompt_args(tmp_path)]
    exit_code = cli.main(argv)

    assert exit_code == 0

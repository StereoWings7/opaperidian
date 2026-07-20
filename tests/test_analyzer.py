from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pytest

from opaperidian.analyzer import PaperAnalyzer
from opaperidian.cost import format_cost_amount, format_cost_report
from opaperidian.provider import CompletionResult, DocumentRef


@dataclass
class FakeCompletion:
    """1回の ``complete`` 呼び出しに対応するダブルの応答仕様。"""

    text: str
    input_tokens: int = 10
    output_tokens: int = 20
    cost_usd: float | None = 0.001
    exc: Exception | None = None


@dataclass
class FakeProvider:
    """``PaperProvider`` を満たすテスト用ダブル。呼び出しを記録する。"""

    completions: list[FakeCompletion]
    handle: str = "fake-handle"
    calls: list[str] = field(default_factory=list)
    prepare_calls: list[Path] = field(default_factory=list)
    prepared_documents: list[DocumentRef] = field(default_factory=list)
    complete_models: list[str] = field(default_factory=list)
    complete_systems: list[str] = field(default_factory=list)
    complete_user_texts: list[str] = field(default_factory=list)
    complete_documents: list[DocumentRef] = field(default_factory=list)
    released: list[DocumentRef] = field(default_factory=list)
    _call_index: int = 0

    def prepare_document(self, pdf_path: Path) -> DocumentRef:
        self.calls.append("prepare")
        self.prepare_calls.append(pdf_path)
        document = DocumentRef(filename=pdf_path.name, handle=self.handle)
        self.prepared_documents.append(document)
        return document

    def complete(
        self, model: str, system: str, user_text: str, document: DocumentRef
    ) -> CompletionResult:
        self.calls.append("complete")
        completion = self.completions[self._call_index]
        self._call_index += 1
        self.complete_models.append(model)
        self.complete_systems.append(system)
        self.complete_user_texts.append(user_text)
        self.complete_documents.append(document)
        if completion.exc is not None:
            raise completion.exc
        return CompletionResult(
            text=completion.text,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            cost_usd=completion.cost_usd,
        )

    def release_document(self, document: DocumentRef) -> None:
        self.calls.append("release")
        self.released.append(document)


def make_analyzer(
    tmp_path: Path,
    provider: FakeProvider,
    tier1_model: str = "model-1",
    tier2_model: str = "model-2",
    provider_name: str = "fake",
) -> PaperAnalyzer:
    tier1_prompt_path = tmp_path / "tier1_prompt.md"
    tier2_prompt_path = tmp_path / "tier2_prompt.md"
    tier1_prompt_path.write_text("TIER1 SYSTEM PROMPT", encoding="utf-8")
    tier2_prompt_path.write_text("TIER2 SYSTEM PROMPT", encoding="utf-8")
    return PaperAnalyzer(
        provider,
        tier1_model=tier1_model,
        tier2_model=tier2_model,
        tier1_prompt_path=str(tier1_prompt_path),
        tier2_prompt_path=str(tier2_prompt_path),
        provider_name=provider_name,
    )


def test_analyze_paper_both_concatenates_tier1_and_tier2_then_cost_report(
    tmp_path: Path,
) -> None:
    provider = FakeProvider([FakeCompletion(text="T1"), FakeCompletion(text="T2")])
    analyzer = make_analyzer(tmp_path, provider)

    result = analyzer.analyze_paper(tmp_path / "paper.pdf", tier="both")

    assert result.startswith("T1\n\nT2")
    assert result.endswith(format_cost_report(analyzer.costs))
    assert provider.calls.count("complete") == 2


def test_tier1_result_is_included_in_tier2_user_text(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="T1"), FakeCompletion(text="T2")])
    analyzer = make_analyzer(tmp_path, provider)

    analyzer.analyze_paper(tmp_path / "paper.pdf", tier="both")

    assert "T1" not in provider.complete_user_texts[0]
    assert "T1" in provider.complete_user_texts[1]


def test_tier1_only_runs_single_completion(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="T1")])
    analyzer = make_analyzer(tmp_path, provider)

    result = analyzer.analyze_paper(tmp_path / "paper.pdf", tier="tier1")

    assert provider.calls.count("complete") == 1
    assert result.startswith("T1")
    assert result.endswith(format_cost_report(analyzer.costs))
    assert len(analyzer.costs) == 1
    assert analyzer.costs[0].tier == "Tier 1"


def test_tier2_runs_both_completions_but_returns_only_tier2(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="T1"), FakeCompletion(text="T2")])
    analyzer = make_analyzer(tmp_path, provider)

    result = analyzer.analyze_paper(tmp_path / "paper.pdf", tier="tier2")

    assert provider.calls.count("complete") == 2
    body = result[: len(result) - len(format_cost_report(analyzer.costs))]
    assert "T1" not in body
    assert "T2" in body


def test_each_tier_uses_its_own_model_and_system_prompt(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="T1"), FakeCompletion(text="T2")])
    analyzer = make_analyzer(
        tmp_path, provider, tier1_model="model-one", tier2_model="model-two"
    )

    analyzer.analyze_paper(tmp_path / "paper.pdf", tier="both")

    assert provider.complete_models[0] == "model-one"
    assert provider.complete_systems[0] == "TIER1 SYSTEM PROMPT"
    assert provider.complete_models[1] == "model-two"
    assert provider.complete_systems[1] == "TIER2 SYSTEM PROMPT"


def test_document_prepared_once_and_shared_by_both_tiers(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="T1"), FakeCompletion(text="T2")])
    analyzer = make_analyzer(tmp_path, provider)

    analyzer.analyze_paper(tmp_path / "paper.pdf", tier="both")

    assert provider.calls.count("prepare") == 1
    assert len(provider.prepared_documents) == 1
    document = provider.prepared_documents[0]
    assert provider.complete_documents[0] is document
    assert provider.complete_documents[1] is document


def test_release_document_called_when_keep_file_false(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="T1"), FakeCompletion(text="T2")])
    analyzer = make_analyzer(tmp_path, provider)

    analyzer.analyze_paper(tmp_path / "paper.pdf", keep_file=False)

    assert provider.calls.count("release") == 1
    assert provider.released == [provider.prepared_documents[0]]


def test_release_document_not_called_when_keep_file_true(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="T1"), FakeCompletion(text="T2")])
    analyzer = make_analyzer(tmp_path, provider)

    analyzer.analyze_paper(tmp_path / "paper.pdf", keep_file=True)

    assert provider.calls.count("release") == 0


def test_analyze_paper_propagates_provider_error(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="", exc=RuntimeError("boom"))])
    analyzer = make_analyzer(tmp_path, provider)

    with pytest.raises(RuntimeError, match="boom"):
        analyzer.analyze_paper(tmp_path / "paper.pdf", keep_file=False)


def test_release_document_called_even_when_completion_raises(tmp_path: Path) -> None:
    provider = FakeProvider([FakeCompletion(text="", exc=RuntimeError("boom"))])
    analyzer = make_analyzer(tmp_path, provider)

    with pytest.raises(RuntimeError):
        analyzer.analyze_paper(tmp_path / "paper.pdf", keep_file=False)

    assert provider.calls.count("release") == 1


def test_costs_are_reset_per_analyze_paper_call(tmp_path: Path) -> None:
    provider = FakeProvider(
        [
            FakeCompletion(text="T1a", input_tokens=1, output_tokens=2, cost_usd=None),
            FakeCompletion(text="T2a", input_tokens=3, output_tokens=4, cost_usd=0.5),
            FakeCompletion(text="T1b", input_tokens=5, output_tokens=6, cost_usd=0.1),
            FakeCompletion(text="T2b", input_tokens=7, output_tokens=8, cost_usd=0.2),
        ]
    )
    analyzer = make_analyzer(tmp_path, provider)

    analyzer.analyze_paper(tmp_path / "paper.pdf")
    assert len(analyzer.costs) == 2
    assert analyzer.costs[0].input_tokens == 1
    assert analyzer.costs[0].cost_usd is None
    assert analyzer.costs[1].input_tokens == 3
    assert analyzer.costs[1].cost_usd == 0.5

    analyzer.analyze_paper(tmp_path / "paper.pdf")
    assert len(analyzer.costs) == 2
    assert analyzer.costs[0].input_tokens == 5
    assert analyzer.costs[1].input_tokens == 7


def test_unknown_cost_from_provider_is_reported_as_na(tmp_path: Path) -> None:
    provider = FakeProvider(
        [
            FakeCompletion(text="T1", cost_usd=None),
            FakeCompletion(text="T2", cost_usd=None),
        ]
    )
    analyzer = make_analyzer(tmp_path, provider)

    result = analyzer.analyze_paper(tmp_path / "paper.pdf")

    assert "n/a" in result
    for entry in analyzer.costs:
        assert entry.cost_usd is None


def _provider_with_file_id_handle(completions: list[FakeCompletion]) -> FakeProvider:
    return FakeProvider(completions, handle="file_abc")


def _provider_with_base64_handle(completions: list[FakeCompletion]) -> FakeProvider:
    return FakeProvider(completions, handle="data:application/pdf;base64,AAAA")


@pytest.mark.parametrize(
    "make_provider", [_provider_with_file_id_handle, _provider_with_base64_handle]
)
def test_same_flow_with_swapped_provider_doubles(
    tmp_path: Path,
    make_provider: Callable[[list[FakeCompletion]], FakeProvider],
) -> None:
    provider = make_provider([FakeCompletion(text="T1"), FakeCompletion(text="T2")])
    analyzer = make_analyzer(tmp_path, provider)

    result = analyzer.analyze_paper(tmp_path / "paper.pdf", tier="both")

    assert provider.calls == ["prepare", "complete", "complete", "release"]
    assert result.startswith("T1\n\nT2")
    assert len(analyzer.costs) == 2


def test_progress_output_is_provider_neutral(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    handle = "data:application/pdf;base64,ZZZZ_SECRET_HANDLE"
    provider = FakeProvider(
        [FakeCompletion(text="T1"), FakeCompletion(text="T2")], handle=handle
    )
    analyzer = make_analyzer(
        tmp_path, provider, tier1_model="model-one", tier2_model="model-two"
    )
    pdf_path = tmp_path / "mypaper.pdf"

    analyzer.analyze_paper(pdf_path, tier="both")

    captured = capsys.readouterr()
    assert "mypaper.pdf" in captured.out
    assert "Tier 1" in captured.out
    assert "Tier 2" in captured.out
    assert "model-one" in captured.out
    assert "model-two" in captured.out
    assert format_cost_amount(0.001) in captured.out
    assert handle not in captured.out


def test_batch_analyze_writes_frontmatter_and_returns_entries(tmp_path: Path) -> None:
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf-1")
    (pdf_folder / "paper2.pdf").write_bytes(b"fake-pdf-2")
    output_folder = tmp_path / "out"

    provider = FakeProvider(
        [
            FakeCompletion(text="T1a"),
            FakeCompletion(text="T2a"),
            FakeCompletion(text="T1b"),
            FakeCompletion(text="T2b"),
        ]
    )
    analyzer = make_analyzer(
        tmp_path, provider, tier1_model="model-one", tier2_model="model-two"
    )

    results = analyzer.batch_analyze(str(pdf_folder), str(output_folder))

    assert len(results) == 2
    md_files = sorted(output_folder.glob("*.md"))
    assert len(md_files) == 2
    filename_pattern = re.compile(r"^(paper1|paper2)_\d{14}\.md$")
    for md_file in md_files:
        assert filename_pattern.match(md_file.name)
        content = md_file.read_text(encoding="utf-8")
        assert content.startswith("---\n")
        assert "source: paper" in content
        assert "tier1_model: model-one" in content
        assert "tier2_model: model-two" in content
        frontmatter, _, body = content.partition("---\n\n")
        assert body.strip() != ""
    for entry in results:
        assert entry.error is None
        assert entry.output is not None


def test_batch_analyze_returns_empty_list_when_no_pdfs(tmp_path: Path) -> None:
    pdf_folder = tmp_path / "empty_pdfs"
    pdf_folder.mkdir()
    output_folder = tmp_path / "out"

    provider = FakeProvider([])
    analyzer = make_analyzer(tmp_path, provider)

    results = analyzer.batch_analyze(str(pdf_folder), str(output_folder))

    assert results == []
    assert provider.calls.count("prepare") == 0


def test_batch_analyze_failed_paper_writes_no_output_file(tmp_path: Path) -> None:
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf-1")
    (pdf_folder / "paper2.pdf").write_bytes(b"fake-pdf-2")
    output_folder = tmp_path / "out"

    provider = FakeProvider(
        [
            FakeCompletion(text="", exc=RuntimeError("boom")),
            FakeCompletion(text="T1b"),
            FakeCompletion(text="T2b"),
        ]
    )
    analyzer = make_analyzer(tmp_path, provider)

    analyzer.batch_analyze(str(pdf_folder), str(output_folder))

    md_files = list(output_folder.glob("*.md"))
    assert len(md_files) == 1


def test_batch_analyze_reports_failure_entry(tmp_path: Path) -> None:
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf-1")
    (pdf_folder / "paper2.pdf").write_bytes(b"fake-pdf-2")
    output_folder = tmp_path / "out"

    provider = FakeProvider(
        [
            FakeCompletion(text="", exc=RuntimeError("boom")),
            FakeCompletion(text="T1b"),
            FakeCompletion(text="T2b"),
        ]
    )
    analyzer = make_analyzer(tmp_path, provider)

    results = analyzer.batch_analyze(str(pdf_folder), str(output_folder))

    by_pdf = {entry.pdf: entry for entry in results}
    failed = by_pdf["paper1.pdf"]
    succeeded = by_pdf["paper2.pdf"]

    assert failed.output is None
    assert failed.error is not None
    assert "boom" in failed.error

    assert succeeded.error is None
    assert succeeded.output is not None
    assert (output_folder / succeeded.output).exists()


def test_batch_analyze_continues_after_failure(tmp_path: Path) -> None:
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf-1")
    (pdf_folder / "paper2.pdf").write_bytes(b"fake-pdf-2")
    output_folder = tmp_path / "out"

    provider = FakeProvider(
        [
            FakeCompletion(text="", exc=RuntimeError("boom")),
            FakeCompletion(text="T1b"),
            FakeCompletion(text="T2b"),
        ]
    )
    analyzer = make_analyzer(tmp_path, provider)

    results = analyzer.batch_analyze(str(pdf_folder), str(output_folder))

    assert len(results) == 2
    assert provider.calls.count("complete") == 3


def test_batch_summary_reports_success_and_failure_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf-1")
    (pdf_folder / "paper2.pdf").write_bytes(b"fake-pdf-2")
    output_folder = tmp_path / "out"

    provider = FakeProvider(
        [
            FakeCompletion(text="", exc=RuntimeError("boom")),
            FakeCompletion(text="T1b"),
            FakeCompletion(text="T2b"),
        ]
    )
    analyzer = make_analyzer(tmp_path, provider)

    analyzer.batch_analyze(str(pdf_folder), str(output_folder))

    captured = capsys.readouterr()
    assert "Succeeded: 1" in captured.out
    assert "Failed: 1" in captured.out
    assert "Batch analysis complete!" not in captured.out


def test_partial_cost_of_failed_paper_is_counted_in_total(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf-1")
    output_folder = tmp_path / "out"

    provider = FakeProvider(
        [
            FakeCompletion(text="T1a", cost_usd=0.001),
            FakeCompletion(text="", exc=RuntimeError("boom")),
        ]
    )
    analyzer = make_analyzer(tmp_path, provider)

    analyzer.batch_analyze(str(pdf_folder), str(output_folder))

    captured = capsys.readouterr()
    assert "0.0010" in captured.out


def test_batch_frontmatter_contains_provider(tmp_path: Path) -> None:
    pdf_folder = tmp_path / "pdfs"
    pdf_folder.mkdir()
    (pdf_folder / "paper1.pdf").write_bytes(b"fake-pdf-1")
    output_folder = tmp_path / "out"

    provider = FakeProvider([FakeCompletion(text="T1a"), FakeCompletion(text="T2a")])
    analyzer = make_analyzer(
        tmp_path,
        provider,
        tier1_model="model-one",
        tier2_model="model-two",
        provider_name="openrouter",
    )

    analyzer.batch_analyze(str(pdf_folder), str(output_folder))

    md_files = list(output_folder.glob("*.md"))
    assert len(md_files) == 1
    content = md_files[0].read_text(encoding="utf-8")
    assert "provider: openrouter" in content
    assert "source: paper1.pdf" in content
    assert "tier1_model: model-one" in content
    assert "tier2_model: model-two" in content

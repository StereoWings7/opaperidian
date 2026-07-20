import dataclasses
from pathlib import Path

import pytest

from opaperidian.cost import CostEntry, format_cost_report
from opaperidian.provider import (
    CompletionResult,
    DocumentRef,
    PaperProvider,
    cost_entry_from_completion,
    prepared_document,
)


class FakeProvider:
    """テスト用のプロバイダダブル。呼び出し順・引数を記録する。

    ``PaperProvider`` を継承しない — 構造的部分型 (Protocol) が
    mypy strict 下で成立することを確認するための素の実装。
    """

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.prepared: list[Path] = []
        self.prepared_documents: list[DocumentRef] = []
        self.released: list[DocumentRef] = []

    def prepare_document(self, pdf_path: Path) -> DocumentRef:
        self.calls.append("prepare")
        self.prepared.append(pdf_path)
        document = DocumentRef(filename=pdf_path.name, handle="fake-handle")
        self.prepared_documents.append(document)
        return document

    def complete(
        self, model: str, system: str, user_text: str, document: DocumentRef
    ) -> CompletionResult:
        self.calls.append("complete")
        return CompletionResult(
            text="fake response", input_tokens=10, output_tokens=20, cost_usd=0.001
        )

    def release_document(self, document: DocumentRef) -> None:
        self.calls.append("release")
        self.released.append(document)


def test_fake_provider_satisfies_paper_provider_protocol() -> None:
    provider: PaperProvider = FakeProvider()

    document = provider.prepare_document(Path("paper.pdf"))
    result = provider.complete(
        model="claude-sonnet-4-6", system="system", user_text="user", document=document
    )
    provider.release_document(document)

    assert isinstance(document, DocumentRef)
    assert isinstance(result, CompletionResult)


def test_completion_result_is_value_object() -> None:
    a = CompletionResult(text="hello", input_tokens=1, output_tokens=2, cost_usd=0.01)
    b = CompletionResult(text="hello", input_tokens=1, output_tokens=2, cost_usd=0.01)

    assert a == b
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(a, "text", "changed")


def test_document_ref_is_value_object() -> None:
    a = DocumentRef(filename="paper.pdf", handle="handle-1")
    b = DocumentRef(filename="paper.pdf", handle="handle-1")

    assert a == b
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(a, "handle", "handle-2")


def test_cost_entry_from_completion_carries_tokens_and_cost() -> None:
    result = CompletionResult(
        text="ignored", input_tokens=1234, output_tokens=567, cost_usd=0.0123
    )

    entry = cost_entry_from_completion("Tier 1", "claude-sonnet-4-6", result)

    assert entry == CostEntry(
        tier="Tier 1",
        model="claude-sonnet-4-6",
        input_tokens=1234,
        output_tokens=567,
        cost_usd=0.0123,
    )


def test_cost_entry_from_completion_preserves_unknown_cost() -> None:
    result = CompletionResult(
        text="ignored", input_tokens=100, output_tokens=50, cost_usd=None
    )

    entry = cost_entry_from_completion("Tier 2", "google/gemini-3-pro", result)

    assert entry.cost_usd is None
    report = format_cost_report([entry])
    assert "n/a" in report


def test_prepared_document_prepares_and_releases() -> None:
    provider = FakeProvider()
    pdf_path = Path("paper.pdf")

    with prepared_document(provider, pdf_path) as document:
        assert document is provider.prepared_documents[-1]

    assert provider.calls == ["prepare", "release"]
    assert provider.released == [document]


def test_prepared_document_releases_on_exception() -> None:
    provider = FakeProvider()
    pdf_path = Path("paper.pdf")

    with pytest.raises(RuntimeError, match="boom"):
        with prepared_document(provider, pdf_path):
            raise RuntimeError("boom")

    assert provider.calls == ["prepare", "release"]


def test_prepared_document_skips_release_when_disabled() -> None:
    provider = FakeProvider()
    pdf_path = Path("paper.pdf")

    with prepared_document(provider, pdf_path, release=False) as document:
        assert document is provider.prepared_documents[-1]

    assert provider.calls == ["prepare"]


def test_prepared_document_passes_path_to_provider() -> None:
    provider = FakeProvider()
    pdf_path = Path("some/where/paper.pdf")

    with prepared_document(provider, pdf_path):
        pass

    assert provider.prepared == [pdf_path]

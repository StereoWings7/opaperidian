from __future__ import annotations

from pathlib import Path
from typing import List

import pytest

from opaperidian.anthropic_provider import FILES_API_BETA, AnthropicProvider
from opaperidian.provider import DocumentRef, PaperProvider, prepared_document


class FakeFileHandle:
    """``client.beta.files.upload`` の戻り値ダブル（``id`` を持つ）。"""

    def __init__(self, file_id: str) -> None:
        self.id = file_id


class FakeFiles:
    """``client.beta.files`` ダブル。呼び出し引数を記録する。"""

    def __init__(
        self, upload_id: str = "file_abc", delete_error: Exception | None = None
    ) -> None:
        self.upload_calls: List[tuple[str, bytes, str]] = []
        self.delete_calls: List[str] = []
        self._upload_id = upload_id
        self._delete_error = delete_error

    def upload(self, *, file: tuple[str, bytes, str]) -> FakeFileHandle:
        self.upload_calls.append(file)
        return FakeFileHandle(self._upload_id)

    def delete(self, file_id: str) -> object:
        self.delete_calls.append(file_id)
        if self._delete_error is not None:
            raise self._delete_error
        return None


class FakeContentBlock:
    """先頭コンテンツブロックダブル（``text`` を持つ）。"""

    def __init__(self, text: str) -> None:
        self.text = text


class FakeUsage:
    def __init__(self, input_tokens: int, output_tokens: int) -> None:
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class FakeMessageResponse:
    def __init__(self, text: str, input_tokens: int, output_tokens: int) -> None:
        self.content: List[FakeContentBlock] = [FakeContentBlock(text)]
        self.usage = FakeUsage(input_tokens, output_tokens)


class FakeMessages:
    """``client.beta.messages`` ダブル。呼び出し引数を記録する。"""

    def __init__(
        self,
        text: str = "ANALYSIS",
        input_tokens: int = 1000,
        output_tokens: int = 2000,
    ) -> None:
        self.create_calls: List[dict[str, object]] = []
        self._text = text
        self._input_tokens = input_tokens
        self._output_tokens = output_tokens

    def create(
        self,
        *,
        model: str,
        max_tokens: int,
        system: str,
        betas: object,
        messages: object,
    ) -> FakeMessageResponse:
        self.create_calls.append(
            {
                "model": model,
                "max_tokens": max_tokens,
                "system": system,
                "betas": betas,
                "messages": messages,
            }
        )
        return FakeMessageResponse(self._text, self._input_tokens, self._output_tokens)


class FakeBeta:
    def __init__(self, files: FakeFiles, messages: FakeMessages) -> None:
        self.files = files
        self.messages = messages


class FakeAnthropicClient:
    """``anthropic.Anthropic`` ダブル。``AnthropicClient`` Protocol を満たす。"""

    def __init__(self, files: FakeFiles | None = None, messages: FakeMessages | None = None) -> None:
        self.beta = FakeBeta(files or FakeFiles(), messages or FakeMessages())


def test_prepare_document_uploads_pdf_and_returns_file_id_handle(tmp_path: Path) -> None:
    pdf_bytes = b"%PDF-1.7 fake"
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(pdf_bytes)
    files = FakeFiles(upload_id="file_abc")
    client = FakeAnthropicClient(files=files)
    provider = AnthropicProvider(client)

    document = provider.prepare_document(pdf_path)

    assert document == DocumentRef(filename="paper.pdf", handle="file_abc")
    assert len(files.upload_calls) == 1
    filename, content, media_type = files.upload_calls[0]
    assert filename == "paper.pdf"
    assert media_type == "application/pdf"
    assert content == pdf_bytes


def test_complete_sends_text_then_document_block() -> None:
    messages = FakeMessages()
    client = FakeAnthropicClient(messages=messages)
    provider = AnthropicProvider(client)
    document = DocumentRef(filename="paper.pdf", handle="file_abc")

    provider.complete(
        model="claude-sonnet-4-6", system="SYS", user_text="USER", document=document
    )

    assert len(messages.create_calls) == 1
    call = messages.create_calls[0]
    assert call["model"] == "claude-sonnet-4-6"
    assert call["system"] == "SYS"
    assert call["max_tokens"] == 8192
    assert call["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "USER"},
                {
                    "type": "document",
                    "source": {"type": "file", "file_id": "file_abc"},
                },
            ],
        }
    ]


def test_complete_passes_files_api_beta() -> None:
    messages = FakeMessages()
    client = FakeAnthropicClient(messages=messages)
    provider = AnthropicProvider(client)
    document = DocumentRef(filename="paper.pdf", handle="file_abc")

    provider.complete(
        model="claude-sonnet-4-6", system="SYS", user_text="USER", document=document
    )

    call = messages.create_calls[0]
    assert call["betas"] == [FILES_API_BETA]


def test_complete_returns_text_and_usage_from_response() -> None:
    messages = FakeMessages(text="ANALYSIS", input_tokens=1000, output_tokens=2000)
    client = FakeAnthropicClient(messages=messages)
    provider = AnthropicProvider(client)
    document = DocumentRef(filename="paper.pdf", handle="file_abc")

    result = provider.complete(
        model="claude-sonnet-4-6", system="SYS", user_text="USER", document=document
    )

    assert result.text == "ANALYSIS"
    assert result.input_tokens == 1000
    assert result.output_tokens == 2000


def test_complete_computes_cost_for_known_model() -> None:
    messages = FakeMessages(input_tokens=1_000_000, output_tokens=1_000_000)
    client = FakeAnthropicClient(messages=messages)
    provider = AnthropicProvider(client)
    document = DocumentRef(filename="paper.pdf", handle="file_abc")

    result = provider.complete(
        model="claude-sonnet-4-6", system="SYS", user_text="USER", document=document
    )

    assert result.cost_usd == pytest.approx(18.0)


def test_complete_reports_unknown_cost_for_unknown_model() -> None:
    messages = FakeMessages()
    client = FakeAnthropicClient(messages=messages)
    provider = AnthropicProvider(client)
    document = DocumentRef(filename="paper.pdf", handle="file_abc")

    result = provider.complete(
        model="some/unknown-model", system="SYS", user_text="USER", document=document
    )

    assert result.cost_usd is None


def test_release_document_deletes_file() -> None:
    files = FakeFiles()
    client = FakeAnthropicClient(files=files)
    provider = AnthropicProvider(client)
    document = DocumentRef(filename="paper.pdf", handle="file_abc")

    provider.release_document(document)

    assert files.delete_calls == ["file_abc"]


def test_release_document_swallows_delete_error(capsys: pytest.CaptureFixture[str]) -> None:
    files = FakeFiles(delete_error=RuntimeError("boom"))
    client = FakeAnthropicClient(files=files)
    provider = AnthropicProvider(client)
    document = DocumentRef(filename="paper.pdf", handle="file_abc")

    provider.release_document(document)

    captured = capsys.readouterr()
    assert "file_abc" in captured.out


def test_anthropic_provider_satisfies_paper_provider_protocol(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.7 fake")
    files = FakeFiles(upload_id="file_abc")
    client = FakeAnthropicClient(files=files)
    provider: PaperProvider = AnthropicProvider(client)

    with prepared_document(provider, pdf_path) as document:
        assert document == DocumentRef(filename="paper.pdf", handle="file_abc")

    assert files.upload_calls
    assert files.delete_calls == ["file_abc"]

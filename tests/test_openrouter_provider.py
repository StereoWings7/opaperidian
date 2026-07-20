from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import List

import pytest

from opaperidian.cost import MODEL_PRICING, calculate_cost
from opaperidian.openrouter_provider import (
    BASE_URL,
    CHAT_COMPLETIONS_PATH,
    CONNECT_TIMEOUT_SECONDS,
    DATA_URL_PREFIX,
    FILE_PARSER_PLUGIN_ID,
    POOL_TIMEOUT_SECONDS,
    READ_TIMEOUT_SECONDS,
    WRITE_TIMEOUT_SECONDS,
    OpenRouterError,
    OpenRouterProvider,
    build_http_client,
)
from opaperidian.provider import DocumentRef, PaperProvider, prepared_document


class FakeResponse:
    """``client.post`` の戻り値ダブル（ステータスコードと ``json()`` を持つ）。"""

    def __init__(self, status_code: int, payload: object) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> object:
        return self._payload


class FakeHTTPClient:
    """``OpenRouterHTTPClient`` ダブル。呼び出し（パス・ボディ）を記録する。"""

    def __init__(self, response: FakeResponse) -> None:
        self.post_calls: List[tuple[str, dict[str, object]]] = []
        self._response = response

    def post(self, path: str, *, json: dict[str, object]) -> FakeResponse:
        self.post_calls.append((path, json))
        return self._response


def _success_payload(
    text: str = "ANALYSIS",
    prompt_tokens: int = 1000,
    completion_tokens: int = 2000,
    cost: float | int | None = None,
) -> dict[str, object]:
    usage: dict[str, object] = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
    }
    if cost is not None:
        usage["cost"] = cost
    return {
        "choices": [{"message": {"content": text}}],
        "usage": usage,
    }


def test_prepare_document_encodes_pdf_as_base64_data_url(tmp_path: Path) -> None:
    pdf_bytes = b"%PDF-1.7 fake pdf content"
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(pdf_bytes)
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider = OpenRouterProvider(client)

    document = provider.prepare_document(pdf_path)

    assert document.filename == "paper.pdf"
    assert document.handle.startswith(DATA_URL_PREFIX)
    encoded = document.handle[len(DATA_URL_PREFIX) :]
    assert base64.b64decode(encoded) == pdf_bytes


def test_prepare_document_makes_no_http_call(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.7 fake")
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider = OpenRouterProvider(client)

    provider.prepare_document(pdf_path)

    assert client.post_calls == []


def test_complete_posts_once_to_chat_completions_with_model_and_system() -> None:
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider = OpenRouterProvider(client)
    document = DocumentRef(
        filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD"
    )

    provider.complete(
        model="google/gemini-3-pro", system="SYS", user_text="USER", document=document
    )

    assert len(client.post_calls) == 1
    path, body = client.post_calls[0]
    assert path == CHAT_COMPLETIONS_PATH
    assert body["model"] == "google/gemini-3-pro"
    assert "SYS" in json.dumps(body)


def test_complete_request_contains_text_part_and_file_part() -> None:
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider = OpenRouterProvider(client)
    document = DocumentRef(
        filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD"
    )

    provider.complete(
        model="google/gemini-3-pro", system="SYS", user_text="USER", document=document
    )

    _, body = client.post_calls[0]
    serialized = json.dumps(body)
    assert "USER" in serialized
    assert document.filename in serialized
    assert document.handle in serialized


def test_complete_request_includes_file_parser_plugin() -> None:
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider = OpenRouterProvider(client)
    document = DocumentRef(
        filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD"
    )

    provider.complete(
        model="google/gemini-3-pro", system="SYS", user_text="USER", document=document
    )

    _, body = client.post_calls[0]
    assert FILE_PARSER_PLUGIN_ID in json.dumps(body)


def test_complete_request_omits_deprecated_usage_field() -> None:
    """``usage: {"include": true}`` を送らないことを固定する。

    当初はこの指定を送っていたが、OpenRouter 公式ドキュメントで
    「非推奨・効果なし。usage は常に自動で全レスポンスに含まれる」と
    確認できたため削除した。誰かが再び追加しないための回帰テスト。
    コストが実際に取れることは
    ``test_complete_uses_provider_reported_cost`` が固定している。
    """
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider = OpenRouterProvider(client)
    document = DocumentRef(
        filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD"
    )

    provider.complete(
        model="google/gemini-3-pro", system="SYS", user_text="USER", document=document
    )

    _, body = client.post_calls[0]
    assert "usage" not in body


def test_complete_returns_text_and_token_usage() -> None:
    client = FakeHTTPClient(
        FakeResponse(
            200,
            _success_payload(text="ANALYSIS", prompt_tokens=1000, completion_tokens=2000),
        )
    )
    provider = OpenRouterProvider(client)
    document = DocumentRef(filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD")

    result = provider.complete(
        model="google/gemini-3-pro", system="SYS", user_text="USER", document=document
    )

    assert result.text == "ANALYSIS"
    assert result.input_tokens == 1000
    assert result.output_tokens == 2000


@pytest.mark.parametrize("api_cost, expected", [(0.0123, 0.0123), (1, 1.0)])
def test_complete_uses_provider_reported_cost(api_cost: float | int, expected: float) -> None:
    model = "claude-sonnet-4-6"
    assert model in MODEL_PRICING  # 既知モデル: calculate_cost を使えば別の値になる
    client = FakeHTTPClient(
        FakeResponse(
            200,
            _success_payload(
                prompt_tokens=1_000_000, completion_tokens=1_000_000, cost=api_cost
            ),
        )
    )
    provider = OpenRouterProvider(client)
    document = DocumentRef(filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD")

    result = provider.complete(
        model=model, system="SYS", user_text="USER", document=document
    )

    assert result.cost_usd == pytest.approx(expected)
    assert isinstance(result.cost_usd, float)
    # calculate_cost() を使っていないことの behaviour 的な固定
    assert result.cost_usd != calculate_cost(model, 1_000_000, 1_000_000)


def test_complete_reports_unknown_cost_when_response_has_no_cost() -> None:
    client = FakeHTTPClient(
        FakeResponse(
            200,
            _success_payload(prompt_tokens=1000, completion_tokens=2000, cost=None),
        )
    )
    provider = OpenRouterProvider(client)
    document = DocumentRef(filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD")

    result = provider.complete(
        model="google/gemini-3-pro", system="SYS", user_text="USER", document=document
    )

    assert result.cost_usd is None
    assert result.input_tokens == 1000
    assert result.output_tokens == 2000


@pytest.mark.parametrize("status_code", [401, 429])
def test_complete_raises_on_error_status(status_code: int) -> None:
    client = FakeHTTPClient(FakeResponse(status_code, {"error": "nope"}))
    provider = OpenRouterProvider(client)
    document = DocumentRef(filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD")

    with pytest.raises(OpenRouterError, match=str(status_code)):
        provider.complete(
            model="google/gemini-3-pro", system="SYS", user_text="USER", document=document
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"choices": []},
        {"no_choices_key": True},
    ],
)
def test_complete_raises_on_malformed_response(payload: dict[str, object]) -> None:
    client = FakeHTTPClient(FakeResponse(200, payload))
    provider = OpenRouterProvider(client)
    document = DocumentRef(filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD")

    with pytest.raises(OpenRouterError):
        provider.complete(
            model="google/gemini-3-pro", system="SYS", user_text="USER", document=document
        )


def test_release_document_is_noop() -> None:
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider = OpenRouterProvider(client)
    document = DocumentRef(filename="paper.pdf", handle=DATA_URL_PREFIX + "QUJD")

    # mypy の func-returns-value を避けるため、束縛メソッド参照を経由してから
    # 呼び出す（`provider.release_document(document)` を直接 `result` に
    # 代入すると、戻り値が None のメソッドへの mypy の警告に触れる）。
    release = provider.release_document
    result = release(document)

    assert result is None
    assert client.post_calls == []


def test_release_document_does_not_raise_for_arbitrary_handle() -> None:
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider = OpenRouterProvider(client)

    provider.release_document(DocumentRef(filename="", handle=""))
    provider.release_document(DocumentRef(filename="x.pdf", handle="not-a-data-url"))

    assert client.post_calls == []


def test_openrouter_provider_satisfies_paper_provider_protocol(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.7 fake")
    client = FakeHTTPClient(FakeResponse(200, _success_payload()))
    provider: PaperProvider = OpenRouterProvider(client)

    with prepared_document(provider, pdf_path) as document:
        provider.complete(
            model="google/gemini-3-pro",
            system="SYS",
            user_text="USER",
            document=document,
        )

    assert len(client.post_calls) == 1


def test_build_http_client_sets_generous_write_and_read_timeouts() -> None:
    """httpx の既定タイムアウト（全項目5秒）を使わないことを固定する。

    OpenRouter 経路は PDF を base64 で本文に埋め込むため、リクエストボディが
    数MBになる。既定の5秒では大きめの論文で送信が完了せず ``WriteTimeout``
    になる。生成待ちも5秒では足りない。
    """
    client = build_http_client("dummy-key")

    assert client.timeout.connect == CONNECT_TIMEOUT_SECONDS
    assert client.timeout.write == WRITE_TIMEOUT_SECONDS
    assert client.timeout.read == READ_TIMEOUT_SECONDS
    assert client.timeout.pool == POOL_TIMEOUT_SECONDS


def test_build_http_client_write_and_read_exceed_httpx_default() -> None:
    """既定5秒より十分に長いことを、具体値に依存せず固定する。"""
    httpx_default_seconds = 5.0

    assert WRITE_TIMEOUT_SECONDS > httpx_default_seconds
    assert READ_TIMEOUT_SECONDS > WRITE_TIMEOUT_SECONDS


def test_build_http_client_targets_openrouter_with_bearer_auth() -> None:
    client = build_http_client("dummy-key")

    # httpx は base_url を正規化して末尾に "/" を付けるため、比較時に除く。
    assert str(client.base_url).rstrip("/") == BASE_URL
    assert client.headers["Authorization"] == "Bearer dummy-key"

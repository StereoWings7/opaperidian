"""``PaperProvider`` の OpenRouter 実装。

OpenAI 互換の ``POST /api/v1/chat/completions`` を使い、PDF を base64 の
data URL としてリクエストに埋め込む（Anthropic のようなアップロードは
行わない）。README_openrouter.md の設計意図に沿う。

## スキーマの出所（未検証）

この増分では WebFetch 相当の手段（ネットワーク到達可能なツール）が
使えなかった（Bash 経由の外部通信もサンドボックスにより拒否された）ため、
OpenRouter 公式ドキュメントには**未照会**。README_openrouter.md に書かれた
形（フィールド名・プラグイン ID・usage accounting の指定方法）をそのまま
採用している。**未検証**であり、保証ではない。

修正が必要になった場合の変更点は次の3箇所に閉じ込めてある:

- リクエストボディを組み立てる純関数 ``_build_request_body``
  （file パート・``plugins``・``usage.include`` の形はここだけに現れる）
- レスポンスを解析する純関数 ``_parse_completion_response``
  （``choices[0].message.content`` / ``usage.prompt_tokens`` /
  ``usage.completion_tokens`` / ``usage.cost`` のキー名はここだけに現れる）
- モジュール定数 ``DATA_URL_PREFIX`` / ``FILE_PARSER_PLUGIN_ID`` /
  ``DEFAULT_PDF_ENGINE`` / ``BASE_URL`` / ``CHAT_COMPLETIONS_PATH``

## クライアント注入の方針

``opaperidian.anthropic_provider`` と同じ狭い構造的 Protocol の手法を踏襲する。
``OpenRouterHTTPClient`` は「``post(path, json=body) -> レスポンス``」相当の
1メソッドのみを要求し、本物の ``httpx.Client`` とテストダブルの両方が
継承なしに満たす。レスポンス側は ``status_code: int`` と ``json() -> object``
のみを要求し、``object`` から先は ``_parse_completion_response`` の中で
``isinstance`` により絞り込む（``Any`` やキャストを使わない）。
base_url と ``Authorization`` ヘッダはクライアント側（``httpx.Client``）が
持つ（``AnthropicProvider`` が API キーを直接持たないのと同じ設計）。
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Protocol

from opaperidian.provider import CompletionResult, DocumentRef

#: base64 PDF の data URL 接頭辞。``prepare_document`` が ``handle`` に
#: 前置し、``complete`` はこれを解釈せずそのまま file パートへ渡す。
DATA_URL_PREFIX = "data:application/pdf;base64,"

#: PDF をテキスト化する OpenRouter プラグインの ID。
FILE_PARSER_PLUGIN_ID = "file-parser"

#: ``file-parser`` プラグインの既定エンジン。本ツールの主用途である科学論文
#: PDF は通常テキスト埋め込み済みのため、無料の ``pdf-text`` を既定とする。
#: スキャン PDF 等で OCR が必要な場合は別エンジン（``mistral-ocr`` 等、有料・
#: ページ課金）が要るが、それはコストレポートに現れない課金を黙って発生させ
#: ないためユーザーが明示的に選ぶべきものであり、設定可能化（CLIフラグ等）
#: はスコープ外（README_openrouter.md §🏗️ OpenRouterProvider）。
DEFAULT_PDF_ENGINE = "pdf-text"

#: OpenRouter API のベース URL。
BASE_URL = "https://openrouter.ai/api/v1"

#: chat completions エンドポイントの ``BASE_URL`` からの相対パス。
CHAT_COMPLETIONS_PATH = "/chat/completions"


class OpenRouterError(Exception):
    """OpenRouter API とのやり取りで異常が起きたことを表す。"""


class _OpenRouterResponse(Protocol):
    """``client.post`` の戻り値の最小契約。"""

    @property
    def status_code(self) -> int: ...

    def json(self) -> object: ...


class OpenRouterHTTPClient(Protocol):
    """``OpenRouterProvider`` が要求する HTTP クライアントの構造的契約。

    本物の ``httpx.Client(base_url=..., headers=...)`` インスタンスと
    テストダブルの両方が、継承なしにこの Protocol を満たす。
    """

    def post(
        self, path: str, /, *, json: dict[str, object]
    ) -> _OpenRouterResponse: ...


def _build_request_body(
    model: str, system: str, user_text: str, document: DocumentRef
) -> dict[str, object]:
    """chat completions リクエストボディを組み立てる（純関数）。

    file パート・``plugins``・``usage.include`` の形はこの関数の中だけに
    現れる（README_openrouter.md §🏗️ OpenRouterProvider の設計意図）。
    """
    messages: list[object] = [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_text},
                {
                    "type": "file",
                    "file": {
                        "filename": document.filename,
                        "file_data": document.handle,
                    },
                },
            ],
        },
    ]
    plugins: list[object] = [
        {"id": FILE_PARSER_PLUGIN_ID, "pdf": {"engine": DEFAULT_PDF_ENGINE}}
    ]
    return {
        "model": model,
        "messages": messages,
        "plugins": plugins,
        "usage": {"include": True},
    }


def _parse_completion_response(data: object) -> CompletionResult:
    """chat completions レスポンスを ``CompletionResult`` にする（純関数）。

    ``choices[0].message.content`` / ``usage.prompt_tokens`` /
    ``usage.completion_tokens`` / ``usage.cost`` のキー名はこの関数の中だけに
    現れる。``cost_usd`` は ``usage.cost`` をそのまま採用し
    （``opaperidian.cost.calculate_cost`` は使わない）、フィールドが無い/
    数値でない場合は ``None``（コスト不明。``0.0`` と偽らない）。
    """
    if not isinstance(data, dict):
        raise OpenRouterError(
            f"Malformed OpenRouter response: expected a JSON object, got {type(data).__name__}"
        )

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise OpenRouterError("Malformed OpenRouter response: missing 'choices'")

    first_choice = choices[0]
    if not isinstance(first_choice, dict):
        raise OpenRouterError("Malformed OpenRouter response: choice is not an object")

    message = first_choice.get("message")
    if not isinstance(message, dict):
        raise OpenRouterError("Malformed OpenRouter response: missing 'message'")

    content = message.get("content")
    if not isinstance(content, str):
        raise OpenRouterError(
            "Malformed OpenRouter response: message content is not text"
        )

    usage = data.get("usage")
    input_tokens = 0
    output_tokens = 0
    cost_usd: float | None = None
    if isinstance(usage, dict):
        prompt_tokens = usage.get("prompt_tokens")
        if isinstance(prompt_tokens, int):
            input_tokens = prompt_tokens
        completion_tokens = usage.get("completion_tokens")
        if isinstance(completion_tokens, int):
            output_tokens = completion_tokens
        cost = usage.get("cost")
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            cost_usd = float(cost)

    return CompletionResult(
        text=content,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost_usd,
    )


class OpenRouterProvider:
    """OpenRouter ``chat/completions`` を使った ``PaperProvider`` 実装。"""

    def __init__(self, client: OpenRouterHTTPClient) -> None:
        self._client = client

    @classmethod
    def from_api_key(cls, api_key: str) -> "OpenRouterProvider":
        """API キーから本物の ``httpx.Client`` を生成して包む。

        環境変数は読まない（``OPENROUTER_API_KEY`` の読み取りは増分6の
        CLI 配線の責務）。
        """
        import httpx

        return cls(
            httpx.Client(
                base_url=BASE_URL,
                headers={"Authorization": f"Bearer {api_key}"},
            )
        )

    def prepare_document(self, pdf_path: Path) -> DocumentRef:
        content = pdf_path.read_bytes()
        encoded = base64.b64encode(content).decode("ascii")
        return DocumentRef(filename=pdf_path.name, handle=DATA_URL_PREFIX + encoded)

    def complete(
        self, model: str, system: str, user_text: str, document: DocumentRef
    ) -> CompletionResult:
        body = _build_request_body(model, system, user_text, document)
        response = self._client.post(CHAT_COMPLETIONS_PATH, json=body)
        if not (200 <= response.status_code < 300):
            raise OpenRouterError(
                f"OpenRouter request failed with status {response.status_code}"
            )
        return _parse_completion_response(response.json())

    def release_document(self, document: DocumentRef) -> None:
        return None

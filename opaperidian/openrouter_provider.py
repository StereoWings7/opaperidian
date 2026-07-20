"""``PaperProvider`` の OpenRouter 実装。

OpenAI 互換の ``POST /api/v1/chat/completions`` を使い、PDF を base64 の
data URL としてリクエストに埋め込む（Anthropic のようなアップロードは
行わない）。README_openrouter.md の設計意図に沿う。

## スキーマの出所（2026-07-20 に公式ドキュメントで検証済み）

当初は公式ドキュメントに照会できず未検証のまま実装したが、後日
OpenRouter 公式ドキュメントと突き合わせて次を確認した:

- エンドポイント・``Authorization: Bearer``・file パートの形
  （``{"type": "file", "file": {"filename", "file_data"}}``）・
  ``file_data`` に data URL 接頭辞が必要なこと・``plugins`` の形・
  ``choices[0].message.content`` / ``usage.prompt_tokens`` /
  ``usage.completion_tokens`` / ``usage.cost`` — **いずれも実装どおりで正しい**
- ``HTTP-Referer`` / ``X-Title`` は**任意**（送らなくてよい）
- 旧 ``pdf-text`` エンジンは**非推奨**で ``cloudflare-ai`` に自動リダイレクト
  されるため、既定を ``cloudflare-ai`` に変更した
- ``usage: {"include": true}`` は**非推奨・効果なし**（usage は常に自動で
  全レスポンスに含まれる）。当初は送っていたが、検証後に削除した
- ``usage.cost`` の単位は公式ドキュメント上「クレジット」と表記される。
  本実装は ``CompletionResult.cost_usd`` に格納しており、Anthropic 側の
  USD 建てコストと同じフィールドで扱っている点に留意

スキーマ変更が必要になった場合の変更点は、引き続き次の3箇所に閉じている:

- リクエストボディを組み立てる純関数 ``_build_request_body``
  （file パート・``plugins`` の形はここだけに現れる）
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

import httpx

from opaperidian.provider import CompletionResult, DocumentRef

#: base64 PDF の data URL 接頭辞。``prepare_document`` が ``handle`` に
#: 前置し、``complete`` はこれを解釈せずそのまま file パートへ渡す。
DATA_URL_PREFIX = "data:application/pdf;base64,"

#: PDF をテキスト化する OpenRouter プラグインの ID。
FILE_PARSER_PLUGIN_ID = "file-parser"

#: ``file-parser`` プラグインの既定エンジン。公式ドキュメントで確認できる
#: エンジンは3つ:
#:
#: - ``cloudflare-ai``: Cloudflare Workers AI で PDF を markdown 化。**無料**
#: - ``mistral-ocr``: スキャン文書・画像入り PDF 向け。**$2 / 1,000ページ**
#: - ``native``: モデルのネイティブファイル入力。入力トークンとして課金
#:
#: 無料の ``cloudflare-ai`` を既定とする。**エンジンを明示しない場合の
#: OpenRouter 既定は native → 非対応なら mistral-ocr** であり、黙って有料側に
#: 落ちるため、常に明示的に指定する。有料エンジンの課金はこのツールの
#: コストレポートに現れないので、選択はユーザーに委ねるべきものだが、
#: 設定可能化（CLIフラグ等）はスコープ外
#: （README_openrouter.md §🏗️ OpenRouterProvider）。
#:
#: 旧 ``pdf-text`` は非推奨で、``cloudflare-ai`` に自動リダイレクトされる。
DEFAULT_PDF_ENGINE = "cloudflare-ai"

#: OpenRouter API のベース URL。
BASE_URL = "https://openrouter.ai/api/v1"

#: chat completions エンドポイントの ``BASE_URL`` からの相対パス。
CHAT_COMPLETIONS_PATH = "/chat/completions"

#: HTTP タイムアウト（秒）。**httpx の既定（connect/read/write/pool すべて 5 秒）
#: をそのまま使ってはいけない。**
#:
#: この経路は PDF を base64 の data URL として**リクエスト本文に埋め込む**ため、
#: ボディが元の PDF の約 4/3 倍まで膨らむ（3MB の論文なら 4MB 超）。既定の
#: 5 秒では送信が完了せず ``httpx.WriteTimeout`` になる。応答も、2-tier の
#: 生成が終わるまで返らないので 5 秒ではまったく足りない。
#:
#: 接続確立とコネクションプール待ちは短くてよい（そこが遅いなら経路の問題）。
CONNECT_TIMEOUT_SECONDS = 10.0
WRITE_TIMEOUT_SECONDS = 300.0
READ_TIMEOUT_SECONDS = 600.0
POOL_TIMEOUT_SECONDS = 10.0


def build_http_client(api_key: str) -> httpx.Client:
    """OpenRouter 向けに設定した ``httpx.Client`` を作る。

    base_url・認証ヘッダ・タイムアウトを一箇所に集約する。ネットワークは
    まだ発生しない（クライアントを構築するだけ）。
    """
    return httpx.Client(
        base_url=BASE_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=httpx.Timeout(
            connect=CONNECT_TIMEOUT_SECONDS,
            write=WRITE_TIMEOUT_SECONDS,
            read=READ_TIMEOUT_SECONDS,
            pool=POOL_TIMEOUT_SECONDS,
        ),
    )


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

    file パート・``plugins`` の形はこの関数の中だけに現れる
    （README_openrouter.md §🏗️ OpenRouterProvider の設計意図）。

    usage accounting を有効化する指定は送らない。``usage: {"include": true}``
    は非推奨で効果がなく、usage は常に自動で全レスポンスに含まれる。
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

        環境変数は読まない（``OPENROUTER_API_KEY`` の読み取りは CLI の責務）。
        """
        return cls(build_http_client(api_key))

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

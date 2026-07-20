"""``PaperProvider`` の Anthropic 実装。

``paper_analyzer_improved.py`` に埋まっていた Anthropic Files API 固有の
処理（アップロード / document ブロック付き ``messages`` 呼び出し / ファイル
削除）を ``PaperProvider`` として切り出したもの。現行実装からの挙動の移設
であり、外部から見た振る舞いは変えない。

## クライアント注入の方針（採用: 第1選択 = 狭い構造的 Protocol）

``AnthropicProvider`` は ``anthropic.Anthropic`` の実インスタンスを
包むアダプタを介さず、``AnthropicClient`` Protocol を直接受け取る。
本物の ``anthropic.Anthropic`` もテストダブルも同じ口（``beta.files.*`` /
``beta.messages.create``）から注入できることを ``uv run mypy --strict``
で確認済み（薄い委譲アダプタは不要だった）。

適合させるために踏んだ2つの技術的ポイント:

1. **Protocol のメンバーは属性ではなく ``@property`` として宣言する。**
   mypy は Protocol の平文の属性宣言（例: ``content: Sequence[object]``）
   を「読み書き両方できる変数」として扱うため、実クラス側の属性型との
   互換判定が**不変（invariant）**になる。``anthropic`` SDK 側の
   ``BetaMessage.content`` は 14 種類の union 型 ``List[BetaContentBlock]``
   であり、これは不変一致では絶対に一致しない。``@property`` として
   宣言すると「読み取り専用」とみなされ、判定が**共変（covariant）**に
   なり、``List[BetaContentBlock]`` は ``Sequence[object]`` の部分型として
   素直に一致する。同じ理由で ``beta`` / ``files`` / ``messages`` 等の
   名前空間アクセサも ``@property`` にしている（SDK 側は
   ``cached_property`` で読み取り専用のため）。
2. **応答コンテンツの型は ``Sequence[object]`` とし、`.text` の取得は
   呼び出し側で ``@runtime_checkable`` な ``_ContentBlock`` Protocol への
   ``isinstance`` 絞り込みで行う。**
   SDK の ``BetaContentBlock`` は ``text`` を持たない要素（``tool_use`` 等）
   を含む union なので、Protocol の型として ``Sequence[HasText]`` を
   要求すると実 SDK 型と一致しない。``Sequence[object]`` まで緩めておき、
   実際に使う先頭要素だけを ``isinstance`` で絞り込むことで、
   ``Any`` や ``cast`` を使わずに mypy strict を通す。
   （先頭ブロックが ``text`` を持たない場合の扱いは対象外。将来増分。）

``anthropic.beta.files.upload`` / ``delete`` は SDK 内部で
``anthropic-beta: files-api-2025-04-14`` ヘッダを常に付与するため、
Protocol 上も呼び出し上も ``betas`` は渡さない。``beta.messages.create``
だけはヘッダを自動付与しないため、明示的に ``betas=[FILES_API_BETA]``
を渡す（README の「beta の渡し方は betas=[...] に揃える」方針）。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Protocol, Sequence, runtime_checkable

from anthropic.types.beta import BetaMessageParam

from opaperidian.cost import calculate_cost
from opaperidian.provider import CompletionResult, DocumentRef

#: Files API (beta) を有効化するビーコン文字列。
#: ``client.beta.messages.create(..., betas=[FILES_API_BETA])`` に使う。
FILES_API_BETA = "files-api-2025-04-14"

#: 現行実装からそのまま引き継いだ既定の max_tokens。
DEFAULT_MAX_TOKENS = 8192


@runtime_checkable
class _ContentBlock(Protocol):
    """応答の先頭コンテンツブロックの最小契約（``text`` のみ使う）。"""

    @property
    def text(self) -> str: ...


class _Usage(Protocol):
    """``messages.create`` 応答の使用量部分の最小契約。"""

    @property
    def input_tokens(self) -> int: ...

    @property
    def output_tokens(self) -> int: ...


class _MessageResponse(Protocol):
    """``messages.create`` の戻り値の最小契約。"""

    @property
    def content(self) -> Sequence[object]: ...

    @property
    def usage(self) -> _Usage: ...


class _FileHandle(Protocol):
    """``files.upload`` の戻り値の最小契約。"""

    @property
    def id(self) -> str: ...


class _FilesNamespace(Protocol):
    """``client.beta.files`` の最小契約。"""

    def upload(self, *, file: tuple[str, bytes, str]) -> _FileHandle: ...

    def delete(self, file_id: str) -> object: ...


class _MessagesNamespace(Protocol):
    """``client.beta.messages`` の最小契約。"""

    def create(
        self,
        *,
        model: str,
        max_tokens: int,
        system: str,
        betas: List[str],
        messages: List[BetaMessageParam],
    ) -> _MessageResponse: ...


class _BetaNamespace(Protocol):
    """``client.beta`` の最小契約。"""

    @property
    def files(self) -> _FilesNamespace: ...

    @property
    def messages(self) -> _MessagesNamespace: ...


class AnthropicClient(Protocol):
    """``AnthropicProvider`` が要求するクライアントの構造的契約。

    本物の ``anthropic.Anthropic`` インスタンスとテストダブルの両方が、
    継承なしにこの Protocol を満たす。
    """

    @property
    def beta(self) -> _BetaNamespace: ...


class AnthropicProvider:
    """Anthropic Files API を使った ``PaperProvider`` 実装。"""

    def __init__(
        self, client: AnthropicClient, max_tokens: int = DEFAULT_MAX_TOKENS
    ) -> None:
        self._client = client
        self._max_tokens = max_tokens

    @classmethod
    def from_api_key(cls, api_key: str) -> "AnthropicProvider":
        """API キーから本物の ``anthropic.Anthropic`` を生成して包む。"""
        import anthropic

        return cls(anthropic.Anthropic(api_key=api_key))

    def prepare_document(self, pdf_path: Path) -> DocumentRef:
        content = pdf_path.read_bytes()
        response = self._client.beta.files.upload(
            file=(pdf_path.name, content, "application/pdf")
        )
        return DocumentRef(filename=pdf_path.name, handle=response.id)

    def complete(
        self, model: str, system: str, user_text: str, document: DocumentRef
    ) -> CompletionResult:
        messages: List[BetaMessageParam] = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {
                        "type": "document",
                        "source": {"type": "file", "file_id": document.handle},
                    },
                ],
            }
        ]
        response = self._client.beta.messages.create(
            model=model,
            max_tokens=self._max_tokens,
            system=system,
            betas=[FILES_API_BETA],
            messages=messages,
        )

        first_block = response.content[0]
        if not isinstance(first_block, _ContentBlock):
            raise TypeError("Anthropic response content block has no text")
        text = first_block.text

        usage = response.usage
        cost_usd = calculate_cost(model, usage.input_tokens, usage.output_tokens)

        return CompletionResult(
            text=text,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=cost_usd,
        )

    def release_document(self, document: DocumentRef) -> None:
        try:
            self._client.beta.files.delete(document.handle)
        except Exception as exc:
            print(f"⚠️  Failed to delete file {document.handle}: {exc}", file=sys.stderr)

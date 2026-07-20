"""論文分析プロバイダの抽象と値オブジェクト。

``PaperAnalyzer``（および将来の呼び出し側）は「PDFを渡してテキストと
トークン使用量を返すもの」としか会話しない。Anthropic 固有の Files API
も OpenRouter 固有の base64 データも、``PaperProvider`` 実装の内側に
閉じ込める。

このモジュールはプロバイダの実装を持たない（``AnthropicProvider`` /
``OpenRouterProvider`` は別増分で追加する）。
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Protocol

from opaperidian.cost import CostEntry


@dataclass(frozen=True)
class DocumentRef:
    """プロバイダに渡した文書への参照（値オブジェクト）。

    ``handle`` はプロバイダ内部表現を包む不透明な文字列ハンドルであり、
    呼び出し側はその中身を解釈しない（Anthropic は ``file_id``、
    OpenRouter は base64 データ相当の値を入れる）。
    """

    filename: str
    handle: str


@dataclass(frozen=True)
class CompletionResult:
    """1回の生成結果（値オブジェクト）。

    ``cost_usd`` はプロバイダが権威を持つ。``None`` はコスト不明を表し、
    ``0.0`` と偽らない（``opaperidian.cost.CostEntry.cost_usd`` と同じ意味）。
    """

    text: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None


class PaperProvider(Protocol):
    """論文分析に必要な最小限のプロバイダ契約。"""

    def prepare_document(self, pdf_path: Path) -> DocumentRef:
        """PDF を以降のリクエストで参照できる形にする。"""
        ...

    def complete(
        self, model: str, system: str, user_text: str, document: DocumentRef
    ) -> CompletionResult:
        """1回の生成を行い、テキストと使用量・コストを返す。"""
        ...

    def release_document(self, document: DocumentRef) -> None:
        """準備した文書の後始末を行う。"""
        ...


def cost_entry_from_completion(
    tier: str, model: str, result: CompletionResult
) -> CostEntry:
    """``CompletionResult`` から ``CostEntry`` を作る。

    トークン数と ``cost_usd``（``None`` を含む）をそのまま引き継ぐ。
    """
    return CostEntry(
        tier=tier,
        model=model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cost_usd=result.cost_usd,
    )


@contextmanager
def prepared_document(
    provider: PaperProvider, pdf_path: Path, release: bool = True
) -> Iterator[DocumentRef]:
    """文書の準備と後始末を行うコンテキストマネージャ。

    入場時に ``prepare_document`` を1回呼びその戻り値を提供する。
    ``release=True`` の場合、退場時に（正常終了・例外送出のいずれでも）
    ``release_document`` をちょうど1回呼ぶ。``release=False`` の場合は
    呼ばない。本体で送出された例外は握り潰さず素通しする。
    ``release_document`` 内で発生した例外の扱いはプロバイダ実装の
    責務であり、ここでは包まない。
    """
    document = provider.prepare_document(pdf_path)
    try:
        yield document
    finally:
        if release:
            provider.release_document(document)

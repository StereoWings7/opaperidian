"""API利用コストの算出とレポート整形。

モデルごとの単価テーブル、トークン数からのコスト算出、Markdown形式の
コストレポート整形を提供する。未知モデルのコストは「不明」（``None``）
として扱われ、``$0.0000`` のように偽の金額を返さない。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence


@dataclass(frozen=True)
class ModelPricing:
    """モデル1種類あたりの単価（USD per 1M tokens）。"""

    input_per_million: float
    output_per_million: float


@dataclass(frozen=True)
class CostEntry:
    """1回のAPI呼び出しに対応するコスト行。"""

    tier: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None


# --- Pricing (USD per million tokens, standard context ≤200K) ---
MODEL_PRICING: Mapping[str, ModelPricing] = {
    "claude-opus-4-6": ModelPricing(input_per_million=5.00, output_per_million=25.00),
    "claude-opus-4-5": ModelPricing(input_per_million=5.00, output_per_million=25.00),
    "claude-sonnet-4-6": ModelPricing(input_per_million=3.00, output_per_million=15.00),
    "claude-sonnet-4-5-20250929": ModelPricing(
        input_per_million=3.00, output_per_million=15.00
    ),
    "claude-sonnet-4-20250514": ModelPricing(
        input_per_million=3.00, output_per_million=15.00
    ),
    "claude-haiku-4-5-20251001": ModelPricing(
        input_per_million=1.00, output_per_million=5.00
    ),
}


def calculate_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """トークン数からコストを計算する（USD）。

    未知モデルの場合はコストが不明であることを表す ``None`` を返す
    （``0.0`` と偽らない）。
    """
    pricing = MODEL_PRICING.get(model)
    if pricing is None:
        return None
    return (
        input_tokens * pricing.input_per_million
        + output_tokens * pricing.output_per_million
    ) / 1_000_000


def format_cost_amount(cost_usd: float | None) -> str:
    """金額を表示用文字列に整形する。不明な場合は ``"n/a"``。"""
    if cost_usd is None:
        return "n/a"
    return f"${cost_usd:.4f}"


def format_cost_report(costs: Sequence[CostEntry]) -> str:
    """コストレポートをMarkdown形式で生成する。

    コスト不明（``cost_usd is None``）の行は ``n/a`` と表示され、
    合計は既知コストの行のみを加算する。
    """
    lines = [
        "",
        "---",
        "",
        "## API利用コスト",
        "",
        "| Tier | Model | Input tokens | Output tokens | Cost (USD) |",
        "|------|-------|-------------|--------------|------------|",
    ]
    total = 0.0
    for c in costs:
        if c.cost_usd is not None:
            total += c.cost_usd
        lines.append(
            f"| {c.tier} | `{c.model}` | "
            f"{c.input_tokens:,} | {c.output_tokens:,} | {format_cost_amount(c.cost_usd)} |"
        )
    lines.append(f"| **合計** | | | | **${total:.4f}** |")
    return "\n".join(lines)

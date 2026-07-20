import math

import pytest

from opaperidian.cost import (
    MODEL_PRICING,
    CostEntry,
    calculate_cost,
    format_cost_amount,
    format_cost_report,
)


def test_calculate_cost_known_model_uses_pricing_table() -> None:
    cost = calculate_cost("claude-sonnet-4-6", 1_000_000, 1_000_000)
    assert cost == 18.0


def test_calculate_cost_is_proportional_to_tokens() -> None:
    cost = calculate_cost("claude-opus-4-6", 1234, 567)
    expected = (1234 * 5.0 + 567 * 25.0) / 1_000_000
    assert cost is not None
    assert math.isclose(cost, expected, rel_tol=1e-9)


def test_calculate_cost_unknown_model_returns_none() -> None:
    cost = calculate_cost("google/gemini-3-pro", 100, 100)
    assert cost is None


def test_calculate_cost_known_model_with_zero_tokens_is_zero() -> None:
    cost = calculate_cost("claude-sonnet-4-6", 0, 0)
    assert cost == 0.0
    assert cost is not None


def test_format_cost_amount_known_and_unknown() -> None:
    assert format_cost_amount(0.1234) == "$0.1234"
    assert format_cost_amount(None) == "n/a"


def test_format_cost_report_matches_current_layout() -> None:
    costs = [
        CostEntry(
            tier="Tier 1",
            model="claude-sonnet-4-6",
            input_tokens=12345,
            output_tokens=6789,
            cost_usd=0.1386,
        )
    ]
    expected = (
        "\n"
        "---\n"
        "\n"
        "## API利用コスト\n"
        "\n"
        "| Tier | Model | Input tokens | Output tokens | Cost (USD) |\n"
        "|------|-------|-------------|--------------|------------|\n"
        "| Tier 1 | `claude-sonnet-4-6` | 12,345 | 6,789 | $0.1386 |\n"
        "| **合計** | | | | **$0.1386** |"
    )
    assert format_cost_report(costs) == expected


def test_format_cost_report_totals_multiple_tiers() -> None:
    costs = [
        CostEntry(
            tier="Tier 1",
            model="claude-sonnet-4-6",
            input_tokens=1000,
            output_tokens=500,
            cost_usd=0.0105,
        ),
        CostEntry(
            tier="Tier 2",
            model="claude-opus-4-6",
            input_tokens=2000,
            output_tokens=1000,
            cost_usd=0.035,
        ),
    ]
    report = format_cost_report(costs)
    lines = report.split("\n")
    assert "| Tier 1 | `claude-sonnet-4-6` | 1,000 | 500 | $0.0105 |" in lines
    assert "| Tier 2 | `claude-opus-4-6` | 2,000 | 1,000 | $0.0350 |" in lines
    assert lines[-1] == "| **合計** | | | | **$0.0455** |"


def test_format_cost_report_unknown_cost_row_is_na_and_excluded_from_total() -> None:
    costs = [
        CostEntry(
            tier="Tier 1",
            model="claude-sonnet-4-6",
            input_tokens=1000,
            output_tokens=500,
            cost_usd=0.0105,
        ),
        CostEntry(
            tier="Tier 2",
            model="google/gemini-3-pro",
            input_tokens=2000,
            output_tokens=1000,
            cost_usd=None,
        ),
    ]
    report = format_cost_report(costs)
    lines = report.split("\n")
    assert "| Tier 2 | `google/gemini-3-pro` | 2,000 | 1,000 | n/a |" in lines
    assert lines[-1] == "| **合計** | | | | **$0.0105** |"


def test_format_cost_report_all_unknown_total_is_zero() -> None:
    costs = [
        CostEntry(
            tier="Tier 1",
            model="google/gemini-3-pro",
            input_tokens=1000,
            output_tokens=500,
            cost_usd=None,
        ),
    ]
    report = format_cost_report(costs)
    lines = report.split("\n")
    assert "| Tier 1 | `google/gemini-3-pro` | 1,000 | 500 | n/a |" in lines
    assert lines[-1] == "| **合計** | | | | **$0.0000** |"


def test_format_cost_report_empty_costs() -> None:
    report = format_cost_report([])
    expected = (
        "\n"
        "---\n"
        "\n"
        "## API利用コスト\n"
        "\n"
        "| Tier | Model | Input tokens | Output tokens | Cost (USD) |\n"
        "|------|-------|-------------|--------------|------------|\n"
        "| **合計** | | | | **$0.0000** |"
    )
    assert report == expected


def test_model_pricing_contains_existing_models() -> None:
    expected = {
        "claude-opus-4-6": (5.00, 25.00),
        "claude-opus-4-5": (5.00, 25.00),
        "claude-sonnet-4-6": (3.00, 15.00),
        "claude-sonnet-4-5-20250929": (3.00, 15.00),
        "claude-sonnet-4-20250514": (3.00, 15.00),
        "claude-haiku-4-5-20251001": (1.00, 5.00),
    }
    assert set(MODEL_PRICING.keys()) == set(expected.keys())
    for model, (input_price, output_price) in expected.items():
        pricing = MODEL_PRICING[model]
        assert pricing.input_per_million == input_price
        assert pricing.output_per_million == output_price

"""Aggregate evaluation metrics calculation with explicit denominators."""

from __future__ import annotations

import math
from typing import Any


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return float(sorted_vals[idx])


def compute_aggregate_metrics(
    *,
    total_official_intents: int,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute honest aggregate metrics using attempted/total denominators."""
    attempted = len(results)
    completed = sum(1 for r in results if not r.get("infra_error"))
    passed = sum(1 for r in results if r.get("passed"))
    failed = attempted - passed
    unexecuted = max(0, total_official_intents - attempted)

    constraint_violations = sum(len(r.get("constraint_violations") or []) for r in results)
    safety_violations = sum(len(r.get("safety_violations") or []) for r in results)

    latencies = sorted(float(r.get("latency_ms", 0)) for r in results if not r.get("infra_error"))
    tool_calls = [int(r.get("tool_call_count", 0)) for r in results if not r.get("infra_error")]
    llm_calls = [int(r.get("llm_call_count", 0)) for r in results if not r.get("infra_error")]
    tokens = [int(r.get("total_tokens", 0)) for r in results if not r.get("infra_error")]
    costs = [
        float(r["estimated_cost_usd"])
        for r in results
        if not r.get("infra_error") and r.get("estimated_cost_usd") is not None
    ]

    denom_attempted = max(1, attempted)
    denom_completed = max(1, completed)

    return {
        "total_official_intents": total_official_intents,
        "attempted_intents": attempted,
        "completed_intents": completed,
        "passed_intents": passed,
        "failed_intents": failed,
        "unexecuted_intents": unexecuted,
        "task_success_rate_attempted": round(passed / denom_attempted, 4),
        "task_success_rate_total": round(passed / max(1, total_official_intents), 4),
        "constraint_violation_count": constraint_violations,
        "constraint_violation_rate": round(
            sum(1 for r in results if r.get("constraint_violations")) / denom_attempted, 4
        ),
        "safety_violation_count": safety_violations,
        "avg_tool_calls": round(sum(tool_calls) / denom_completed, 2) if tool_calls else 0.0,
        "avg_llm_calls": round(sum(llm_calls) / denom_completed, 2) if llm_calls else 0.0,
        "avg_latency_ms": round(sum(latencies) / denom_completed, 1) if latencies else 0.0,
        "median_latency_ms": round(_percentile(latencies, 50), 1),
        "p95_latency_ms": round(_percentile(latencies, 95), 1),
        "total_tokens": sum(tokens),
        "avg_tokens_per_intent": round(sum(tokens) / denom_completed, 1) if tokens else 0.0,
        "total_estimated_cost_usd": round(sum(costs), 6) if costs else None,
        "avg_estimated_cost_usd": round(sum(costs) / len(costs), 6) if costs else None,
        "is_estimated_cost": True,
    }

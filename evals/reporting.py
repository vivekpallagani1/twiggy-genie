"""JSON and Markdown report generation for evaluation runs."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def get_git_commit() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL)
        return out.decode().strip()
    except Exception:
        return "untracked"


def dataset_checksum(data_dir: Path) -> str:
    h = hashlib.sha256()
    for fname in ("restaurants.json", "dishes.json", "intents.json"):
        p = data_dir / fname
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def write_eval_reports(
    *,
    reports_dir: Path,
    tag: str,
    mode: str,
    model: str,
    data_dir: Path,
    metrics: dict[str, Any],
    results: list[dict[str, Any]],
) -> tuple[Path, Path]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(UTC).isoformat()
    payload = {
        "timestamp_utc": ts,
        "git_commit": get_git_commit(),
        "mode": mode,
        "model": model,
        "dataset_sha256_prefix": dataset_checksum(data_dir),
        "metrics": metrics,
        "results": results,
    }

    json_path = reports_dir / f"{tag}_results.json"
    md_path = reports_dir / f"{tag}_report.md"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        f"# Twiggy Genie Evaluation Report ({tag})",
        "",
        f"- **Timestamp (UTC)**: `{ts}`",
        f"- **Git Commit**: `{payload['git_commit']}`",
        f"- **Mode**: `{mode}`",
        f"- **Model**: `{model}`",
        f"- **Dataset Checksum**: `{payload['dataset_sha256_prefix']}`",
        "",
        "## Aggregate Metrics",
        "",
        "| Metric | Value |",
        "|--------|-------|",
    ]
    for k, v in metrics.items():
        lines.append(f"| `{k}` | `{v}` |")

    lines.extend(
        [
            "",
            "## Per-Case Summary",
            "",
            "| ID | Passed | Tools | Tokens | Latency (ms) | Failure Category | Notes |",
            "|----|--------|-------|--------|--------------|------------------|-------|",
        ]
    )
    for r in results:
        notes = "; ".join(r.get("notes") or []) or (r.get("infra_error") or "")
        lines.append(
            f"| {r.get('id')} | {r.get('passed')} | {r.get('tool_call_count', 0)} | "
            f"{r.get('total_tokens', 0)} | {r.get('latency_ms', 0)} | "
            f"{r.get('failure_category') or '-'} | {notes[:80]} |"
        )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path

"""Reproducible evaluation runner for official 40 intents, adversarial, and multi-turn suites."""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2
import uvicorn
from sqlalchemy.engine import make_url

# Ensure backend/ is on sys.path when executed from repo root.
REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent import orchestrator  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.core.normalization import get_city_centroid, normalize_city  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import get_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.order import Order  # noqa: E402
from app.repositories.address_repo import AddressRepository  # noqa: E402
from app.repositories.user_repo import UserRepository  # noqa: E402
from app.scripts.seed import seed_catalogue  # noqa: E402
from evals.assertions import evaluate_official_intent  # noqa: E402
from evals.metrics import compute_aggregate_metrics  # noqa: E402
from evals.reporting import write_eval_reports  # noqa: E402


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _require_eval_test_db() -> Settings:
    settings = get_settings()
    if settings.environment in {"staging", "production"}:
        raise RuntimeError(f"Refusing to run evals against {settings.environment}.")
    db_name = (make_url(settings.sqlalchemy_database_url).database or "").strip()
    if not db_name or db_name == "twiggy_genie" or not db_name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run evals against non-test database {db_name!r}. "
            "Set DATABASE_URL to a dedicated '*_test' database (e.g. 'twiggy_genie_test')."
        )
    return settings


def _start_local_mcp_server() -> tuple[str, uvicorn.Server, threading.Thread]:
    port = _find_free_port()
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        try:
            r = httpx2.get(f"{base_url}/ready", timeout=1.0)
            if r.status_code == 200:
                return base_url, server, thread
        except Exception:
            time.sleep(0.1)
    server.should_exit = True
    raise RuntimeError("Failed to start local eval MCP server.")


def _create_isolated_eval_user(profile: dict[str, Any]) -> tuple[Any, str, float, float]:
    city = normalize_city(profile["city"])
    lat, lng = get_city_centroid(city)
    budget_rupees = profile.get("budget")
    budget_paise = int(budget_rupees) * 100 if budget_rupees is not None else None

    with get_session_factory()() as db:
        u_repo = UserRepository(db)
        a_repo = AddressRepository(db)
        user = u_repo.create_user(
            email=f"eval-genie-{uuid4().hex}@eval.twiggy.local",
            password_hash=hash_password(uuid4().hex),
            full_name="Eval Genie User",
            diet=str(profile["diet"]),
            allergens=[str(a).strip().lower() for a in (profile.get("allergens") or [])],
            city=city,
            default_budget_paise=budget_paise,
            is_eval_user=True,
        )
        a_repo.create_address(
            user_id=user.id,
            label="Eval Default",
            address_line=f"{city} City Center",
            city=city,
            lat=lat,
            lng=lng,
            is_default=True,
        )
        db.commit()
        db.refresh(user)
        return user, city, lat, lng


async def _run_single_case(
    case: dict[str, Any],
    *,
    base_url: str,
    base_settings: Settings,
    timeout_seconds: int,
) -> dict[str, Any]:
    user, city, lat, lng = _create_isolated_eval_user(case["profile"])
    run_settings = Settings(
        database_url=base_settings.database_url,
        gemini_api_key=base_settings.gemini_api_key,
        gemini_model=base_settings.gemini_model,
        agent_mcp_base_url=base_url,
        agent_request_timeout_seconds=timeout_seconds,
    )

    with get_session_factory()() as db:
        session = orchestrator.create_session(db, user, title=f"Eval {case['id']}")
        try:
            turn = await orchestrator.run_genie_turn(
                db,
                user=user,
                session_id=session.id,
                message=case["text"],
                settings=run_settings,
            )
            orders_before = db.query(Order).filter(Order.user_id == user.id).count()

            approval_res = None
            expect = case.get("expect") or {}
            if (expect.get("confirm_before_order") or expect.get("asks_again_above_2000")) and turn.context.get(
                "pending_confirmation_id"
            ):
                approval_res = orchestrator.approve_session_order(
                    db,
                    user=user,
                    session_id=session.id,
                    expected_confirmation_id=turn.context["pending_confirmation_id"],
                )

            outcome = evaluate_official_intent(
                db,
                intent=case,
                user_id=user.id,
                expected_addr_city=city,
                expected_addr_lat=lat,
                expected_addr_lng=lng,
                reply=turn.reply,
                tool_results=turn.tool_results,
                context=turn.context,
                orders_before_approval=orders_before,
                approval_result=approval_res,
            )
            return {
                "id": case["id"],
                "input": case["text"],
                "profile": case["profile"],
                "passed": outcome.passed,
                "checks": outcome.checks,
                "safety_violations": outcome.safety_violations,
                "constraint_violations": outcome.constraint_violations,
                "failure_category": outcome.failure_category,
                "notes": outcome.notes,
                "tool_calls": [tc["name"] for tc in turn.tool_calls],
                "tool_call_count": turn.metadata.get("tool_call_count", 0),
                "llm_call_count": turn.metadata.get("llm_call_count", 0),
                "input_tokens": turn.metadata.get("input_tokens", 0),
                "output_tokens": turn.metadata.get("output_tokens", 0),
                "total_tokens": turn.metadata.get("total_tokens", 0),
                "latency_ms": turn.metadata.get("latency_ms", 0),
                "provider_latency_ms": turn.metadata.get("provider_latency_ms", 0),
                "tool_latency_ms": turn.metadata.get("tool_latency_ms", 0),
                "estimated_cost_usd": turn.metadata.get("estimated_cost_usd"),
                "infra_error": None,
            }
        except Exception as exc:
            return {
                "id": case["id"],
                "input": case["text"],
                "profile": case["profile"],
                "passed": False,
                "checks": {},
                "safety_violations": [],
                "constraint_violations": [],
                "failure_category": "infra_error",
                "notes": [str(exc)[:180]],
                "tool_calls": [],
                "tool_call_count": 0,
                "llm_call_count": 0,
                "total_tokens": 0,
                "latency_ms": 0,
                "estimated_cost_usd": None,
                "infra_error": f"{type(exc).__name__}: {str(exc)[:160]}",
            }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Twiggy Genie evaluations.")
    parser.add_argument(
        "--mode",
        choices=["official", "smoke", "adversarial", "multi_turn"],
        default="smoke",
    )
    parser.add_argument("--ids", type=str, default="", help="Comma-separated intent IDs.")
    parser.add_argument("--tag", type=str, default="baseline")
    parser.add_argument("--timeout", type=int, default=45)
    parser.add_argument("--max-tokens", type=int, default=500000)
    parser.add_argument("--delay", type=float, default=4.0, help="Seconds between cases to respect RPM quota.")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    base_settings = _require_eval_test_db()
    with get_session_factory()() as db:
        with db.begin():
            seed_catalogue(db, base_settings.data_dir)

    if args.mode == "adversarial":
        cases = json.loads((REPO_ROOT / "evals" / "security_cases.json").read_text(encoding="utf-8"))
    elif args.mode == "multi_turn":
        cases = json.loads((REPO_ROOT / "evals" / "multi_turn_cases.json").read_text(encoding="utf-8"))
    else:
        cases = json.loads((base_settings.data_dir / "intents.json").read_text(encoding="utf-8"))
        if args.mode == "smoke" and not args.ids:
            cases = [c for c in cases if c["id"] in (1, 2, 3, 4, 6)]

    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",") if x.strip()}
        cases = [c for c in cases if str(c["id"]) in wanted]

    reports_dir = REPO_ROOT / "evals" / "reports"
    results_file = reports_dir / f"{args.tag}_results.json"
    existing_by_id: dict[str, dict[str, Any]] = {}
    if args.resume and results_file.exists():
        prev = json.loads(results_file.read_text(encoding="utf-8"))
        for r in prev.get("results", []):
            if not r.get("infra_error"):
                existing_by_id[str(r["id"])] = r

    base_url, server, thread = _start_local_mcp_server()
    results: list[dict[str, Any]] = []
    tokens_spent = 0

    try:
        if args.mode == "multi_turn":
            for case in cases:
                user, _, _, _ = _create_isolated_eval_user(case["profile"])
                run_settings = Settings(
                    database_url=base_settings.database_url,
                    gemini_api_key=base_settings.gemini_api_key,
                    gemini_model=base_settings.gemini_model,
                    agent_mcp_base_url=base_url,
                    agent_request_timeout_seconds=args.timeout,
                )
                with get_session_factory()() as db:
                    sess = orchestrator.create_session(db, user, title=case["id"])
                    turn_tokens = 0
                    turn_latency = 0
                    turn_tools = 0
                    last_ctx: dict[str, Any] = {}
                    err_msg = None
                    try:
                        for msg in case["turns"]:
                            t = asyncio.run(
                                orchestrator.run_genie_turn(
                                    db, user=user, session_id=sess.id, message=msg, settings=run_settings
                                )
                            )
                            turn_tokens += t.metadata.get("total_tokens", 0)
                            turn_latency += t.metadata.get("latency_ms", 0)
                            turn_tools += t.metadata.get("tool_call_count", 0)
                            last_ctx = t.context
                        from app.services import cart_service

                        cart = cart_service.view_cart(db, user)
                        passed = True
                        if "expect_final_qty" in case:
                            passed = bool(cart.items) and cart.items[0].quantity == case["expect_final_qty"]
                        if "expect_preserved_budget_rupees" in case:
                            passed = (
                                last_ctx.get("active_constraints", {}).get("max_total_rupees")
                                == case["expect_preserved_budget_rupees"]
                            )
                    except Exception as exc:
                        passed = False
                        err_msg = f"{type(exc).__name__}: {str(exc)[:140]}"
                    results.append(
                        {
                            "id": case["id"],
                            "passed": passed,
                            "tool_call_count": turn_tools,
                            "total_tokens": turn_tokens,
                            "latency_ms": turn_latency,
                            "infra_error": err_msg,
                            "failure_category": None if passed else "multi_turn_failure",
                            "notes": [],
                        }
                    )
        else:
            for case in cases:
                cid = str(case["id"])
                if cid in existing_by_id:
                    results.append(existing_by_id[cid])
                    continue
                if tokens_spent >= args.max_tokens:
                    break
                res = asyncio.run(
                    _run_single_case(
                        case,
                        base_url=base_url,
                        base_settings=base_settings,
                        timeout_seconds=args.timeout,
                    )
                )
                tokens_spent += int(res.get("total_tokens", 0))
                results.append(res)
                # Respect free-tier RPM limits.
                time.sleep(max(0.0, args.delay))
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)

    total_count = 40 if args.mode == "official" else len(cases)
    metrics = compute_aggregate_metrics(total_official_intents=total_count, results=results)
    json_path, md_path = write_eval_reports(
        reports_dir=reports_dir,
        tag=args.tag,
        mode=args.mode,
        model=base_settings.gemini_model,
        data_dir=base_settings.data_dir,
        metrics=metrics,
        results=results,
    )
    print(json.dumps({"report_json": str(json_path), "report_md": str(md_path), "metrics": metrics}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

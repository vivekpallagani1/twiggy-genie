"""Mandatory competition evaluation token endpoint (POST /api/eval/token)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.rate_limit import enforce_eval_rate_limit
from app.db.session import get_db
from app.schemas.auth import EvalTokenRequest, EvalTokenResponse
from app.services import auth_service

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=EvalTokenResponse, status_code=status.HTTP_200_OK)
def issue_eval_token(
    request: Request,
    payload: EvalTokenRequest,
    session: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create an isolated evaluation user + default city address and return an mcp:external Bearer JWT."""
    enforce_eval_rate_limit(request)
    return auth_service.create_eval_user_and_token(session, payload)

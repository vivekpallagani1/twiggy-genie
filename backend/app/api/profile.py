"""User profile REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedPrincipal, require_web_user
from app.db.session import get_db
from app.schemas.preference import (
    PreferenceSettingsUpdateRequest,
    PreferenceSummaryResponse,
)
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest
from app.services import preference_service, profile_service

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileResponse, status_code=status.HTTP_200_OK)
def get_my_profile(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
) -> ProfileResponse:
    return profile_service.get_profile(principal.user)


@router.patch("", response_model=ProfileResponse, status_code=status.HTTP_200_OK)
def patch_my_profile(
    payload: ProfileUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> ProfileResponse:
    return profile_service.update_profile(session, principal.user, payload)


@router.get("/preferences", response_model=PreferenceSummaryResponse, status_code=status.HTTP_200_OK)
def get_my_preferences(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> PreferenceSummaryResponse:
    return preference_service.get_preferences(session, principal.user)


@router.delete(
    "/preferences", response_model=PreferenceSummaryResponse, status_code=status.HTTP_200_OK
)
def reset_my_preferences(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> PreferenceSummaryResponse:
    return preference_service.reset_preferences(session, principal.user)


@router.patch(
    "/preferences/settings",
    response_model=PreferenceSummaryResponse,
    status_code=status.HTTP_200_OK,
)
def update_my_preference_settings(
    payload: PreferenceSettingsUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> PreferenceSummaryResponse:
    return preference_service.update_preference_settings(
        session, principal.user, personalization_enabled=payload.personalization_enabled
    )

"""Domain service for user profile retrieval and safety-versioned updates."""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest


def to_profile_response(user: User) -> ProfileResponse:
    return ProfileResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        diet=user.diet,
        allergens=list(user.allergens or []),
        city=user.city,
        default_budget_paise=user.default_budget_paise,
        default_budget_rupees=(
            user.default_budget_paise // 100 if user.default_budget_paise is not None else None
        ),
        profile_version=user.profile_version,
        is_eval_user=user.is_eval_user,
        updated_at=user.updated_at,
    )


def get_profile(user: User) -> ProfileResponse:
    return to_profile_response(user)


def update_profile(
    session: Session, user: User, payload: ProfileUpdateRequest
) -> ProfileResponse:
    repo = UserRepository(session)
    locked_user = repo.get_by_id_for_update(user.id)
    if locked_user is None:
        raise AppError(status_code=404, code="USER_NOT_FOUND", message="User not found.")
    user = locked_user
    fields_set = payload.model_fields_set
    safety_changed = False

    if "email" in fields_set and payload.email is not None and payload.email != user.email:
        existing = repo.get_by_email(payload.email)
        if existing is not None and existing.id != user.id:
            raise AppError(
                status_code=409,
                code="EMAIL_ALREADY_EXISTS",
                message="An account with this email already exists.",
            )
        user.email = payload.email

    if "full_name" in fields_set:
        user.full_name = payload.full_name

    if "diet" in fields_set and payload.diet is not None and payload.diet != user.diet:
        user.diet = payload.diet
        safety_changed = True

    if "allergens" in fields_set and payload.allergens is not None:
        if list(user.allergens or []) != payload.allergens:
            user.allergens = payload.allergens
            safety_changed = True

    if "city" in fields_set and payload.city != user.city:
        user.city = payload.city
        # City changes affect delivery-area assumptions and invalidate pending confirmations.
        safety_changed = True

    if "default_budget_rupees" in fields_set:
        user.default_budget_paise = (
            payload.default_budget_rupees * 100
            if payload.default_budget_rupees is not None
            else None
        )

    invalidated_count = 0
    if safety_changed:
        user.profile_version += 1
        invalidated_count = repo.invalidate_pending_confirmations_for_user(user.id)

    try:
        repo.write_audit_log(
            user_id=user.id,
            action="PROFILE_UPDATED",
            channel="web",
            outcome="ALLOW",
            resource_type="user",
            resource_id=str(user.id),
            detail={
                "safety_changed": safety_changed,
                "profile_version": user.profile_version,
                "invalidated_confirmations": invalidated_count,
            },
        )
        session.commit()
        session.refresh(user)
        return to_profile_response(user)
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            status_code=409,
            code="EMAIL_ALREADY_EXISTS",
            message="An account with this email already exists.",
        ) from exc

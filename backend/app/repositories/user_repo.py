"""Repository for user accounts, refresh tokens, audit logs, and user-level confirmation invalidation."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.order import Confirmation
from app.models.system import AuditLog
from app.models.user import RefreshToken, User


class UserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_id(self, user_id: UUID) -> User | None:
        return self.session.get(User, user_id)

    def get_by_id_for_update(self, user_id: UUID) -> User | None:
        stmt = (
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.session.scalar(stmt)

    def get_by_email(self, normalized_email: str) -> User | None:
        stmt = select(User).where(User.email == normalized_email)
        return self.session.scalar(stmt)

    def create_user(
        self,
        *,
        email: str,
        password_hash: str,
        full_name: str | None,
        diet: str,
        allergens: list[str],
        city: str | None,
        default_budget_paise: int | None,
        is_eval_user: bool = False,
    ) -> User:
        user = User(
            email=email,
            password_hash=password_hash,
            full_name=full_name,
            diet=diet,
            allergens=allergens,
            city=city,
            default_budget_paise=default_budget_paise,
            is_eval_user=is_eval_user,
            is_active=True,
        )
        self.session.add(user)
        self.session.flush()
        return user

    def create_refresh_token(
        self,
        *,
        user_id: UUID,
        family_id: UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> RefreshToken:
        token = RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self.session.add(token)
        self.session.flush()
        return token

    def get_refresh_token_for_update(self, token_hash: str) -> RefreshToken | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        return self.session.scalar(stmt)

    def revoke_token_family(self, family_id: UUID, revoked_at: datetime) -> int:
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=revoked_at)
        )
        result = self.session.execute(stmt)
        return int(result.rowcount or 0)

    def invalidate_pending_confirmations_for_user(self, user_id: UUID) -> int:
        stmt = (
            update(Confirmation)
            .where(Confirmation.user_id == user_id, Confirmation.status == "PENDING")
            .values(status="INVALIDATED")
        )
        result = self.session.execute(stmt)
        return int(result.rowcount or 0)

    def write_audit_log(
        self,
        *,
        user_id: UUID | None,
        action: str,
        channel: str,
        outcome: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            user_id=user_id,
            action=action,
            channel=channel,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            detail_json=detail or {},
        )
        self.session.add(entry)
        self.session.flush()
        return entry

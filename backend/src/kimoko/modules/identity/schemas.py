"""HTTP schemas of `identity` (API_SPECIFICATION.md §8.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

from kimoko.modules.identity.domain.invitations import EMAIL_MAX_LENGTH
from kimoko.modules.identity.domain.profile import (
    DISPLAY_NAME_MAX_LENGTH,
    is_valid_orcid,
    normalize_display_name,
)

# H-16: languages of the interface (`core.i18n.SUPPORTED_LOCALES`).
Locale = Literal["fr", "en"]


class OrganizationSummary(BaseModel):
    id: UUID
    slug: str
    name: str
    is_main: bool


class MembershipOut(BaseModel):
    organization: OrganizationSummary
    roles: list[str] = Field(description="Rôles dans cette organisation (codes techniques).")


class PendingInvitationOut(BaseModel):
    id: UUID
    organization: OrganizationSummary
    roles: list[str] = Field(description="Rôles accordés à l'acceptation (codes techniques).")
    expires_at: datetime


class MeOut(BaseModel):
    id: UUID
    display_name: str
    email: str
    orcid: str | None
    locale: str
    memberships: list[MembershipOut] = Field(
        description="Adhésions actives, les plus anciennes d'abord."
    )
    default_organization_id: UUID | None = Field(
        description="Organisation proposée comme organisation active (H-29)."
    )
    platform_roles: list[str]
    pending_invitations: list[PendingInvitationOut] = Field(
        description="Invitations en attente, non expirées, les plus anciennes d'abord (H-28)."
    )


class MeUpdate(BaseModel):
    """Only the fields present are changed; `orcid: null` removes the ORCID iD."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=DISPLAY_NAME_MAX_LENGTH * 2)
    orcid: str | None = None
    locale: Locale | None = None

    @field_validator("display_name", mode="before")
    @classmethod
    def _display_name(cls, value: object) -> object:
        if value is None:
            raise ValueError("display_name cannot be null")
        if isinstance(value, str):
            name = normalize_display_name(value)
            if name is None:
                raise ValueError(f"display_name must be 1 to {DISPLAY_NAME_MAX_LENGTH} characters")
            return name
        return value

    @field_validator("orcid")
    @classmethod
    def _orcid(cls, value: str | None) -> str | None:
        if value is not None and not is_valid_orcid(value):
            raise ValueError("orcid must be a valid ORCID iD (0000-0000-0000-000X)")
        return value

    @field_validator("locale", mode="before")
    @classmethod
    def _locale_not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("locale cannot be null")
        return value


class OrganizationCan(BaseModel):
    manage_members: bool
    manage_settings: bool


class OrganizationOut(BaseModel):
    id: UUID
    slug: str
    name: str
    is_main: bool
    hosting_country: str
    public_profile: dict[str, JsonValue]
    settings: dict[str, JsonValue] | None = Field(
        description="Paramètres de l'organisation, présents seulement pour `org_admin` avec "
        "second facteur ; `null` sinon."
    )
    can: OrganizationCan


class MemberOut(BaseModel):
    user_id: UUID
    display_name: str
    email: str
    roles: list[str] = Field(description="Rôles dans l'organisation (codes techniques).")
    joined_at: datetime


class MemberPageOut(BaseModel):
    """Page de membres (API_SPECIFICATION.md §6)."""

    items: list[MemberOut]
    next_cursor: str | None


class MemberRolesIn(BaseModel):
    """Nouveaux rôles du membre : remplacent tous ses rôles dans l'organisation."""

    model_config = ConfigDict(extra="forbid")

    roles: list[str] = Field(
        max_length=16, description="Codes techniques ; liste vide = membre sans rôle."
    )


class InvitationIn(BaseModel):
    """Invitation d'une adresse avec des rôles, accordés quand la personne accepte (H-28)."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=EMAIL_MAX_LENGTH * 2)
    roles: list[str] = Field(
        max_length=16, description="Codes techniques ; liste vide = membre sans rôle."
    )


class InvitationOut(BaseModel):
    id: UUID
    email: str = Field(description="Adresse en minuscules.")
    roles: list[str]
    expires_at: datetime


class NotificationOut(BaseModel):
    """Notification de l'organisation active adressée à l'appelant (DB-20). Aucun contenu :
    l'écran traduit `kind` et lit l'objet avec les droits du lecteur."""

    id: UUID
    kind: str = Field(description="Type de notification (code technique, clé i18n).")
    object_type: str
    object_id: UUID
    params: dict[str, JsonValue] = Field(description="Identifiants et paramètres i18n.")
    created_at: datetime
    read_at: datetime | None


class NotificationPageOut(BaseModel):
    """Page de notifications, les plus récentes d'abord (API_SPECIFICATION.md §6)."""

    items: list[NotificationOut]
    next_cursor: str | None

"""`AccessPolicy`: the only point of authorisation decision (SECURITY_MODEL.md §6, INV-4, INV-5).

Decision, for a permission and a `TenantContext`:

1. the *entitled roles*: roles of the context that the matrix grants the permission, keeping only
   the roles of the context's scope (organisation and document roles in an organisation, platform
   roles on the platform: a platform role never acts inside an organisation, INV-5);
2. the *grants* of those roles, decided for a resource by the rule that the owning module
   registered in the `PolicyRegistry` (its `policies.py`). Without a rule, only `all` grants
   anything: a qualified grant (`own`, `invited`...) is refused until its module exists;
3. the second factor (SEC-01): a role whose exercise requires it counts only with a token that
   attests it. Entitled through such roles only → `403 MFA_REQUIRED`, raised by the injected
   `SecondFactorPolicy` (`identity`, which `core` cannot import).

`require` raises `NOT_FOUND` when the resource is not readable (API-02, same answer as an absent
resource), `FORBIDDEN_ACTION` when it is readable but the action is not allowed. `filter_query`
adds the rights predicate to the `WHERE` of the query itself, hence before ordering, limits and
counts (INV-4). `can` feeds the `can` object of responses (API-04) and never authorises.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Protocol, TypeVar

from sqlalchemy import ColumnElement, Select, false

from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.security.permissions import (
    PERMISSION_MATRIX,
    ROLE_SCOPES,
    SYSTEM_ACTOR_GRANTS,
    Grant,
    Permission,
    RoleScope,
)
from kimoko.core.tenancy import ContextKind, TenantContext, require_context

# Any: the row type of the query is the caller's; `filter_query` only adds a WHERE clause.
_SelectT = TypeVar("_SelectT", bound=Select[Any])

# Roles held on a document (`document_member`) rather than in `membership_role`: every member of
# the organisation is a candidate, and the module rule decides whether they hold it (H-08).
_DOCUMENT_ROLES: Final = frozenset(
    role for role, scope in ROLE_SCOPES.items() if scope is RoleScope.DOCUMENT
)
_SCOPES_OF_CONTEXT: Final[Mapping[ContextKind, frozenset[RoleScope]]] = {
    ContextKind.ORGANIZATION: frozenset({RoleScope.ORGANIZATION, RoleScope.DOCUMENT}),
    ContextKind.PLATFORM: frozenset({RoleScope.PLATFORM}),
    ContextKind.SYSTEM: frozenset(),
}


class SecondFactorPolicy(Protocol):
    """Second factor of sensitive roles, provided by `identity` (SEC-01)."""

    def requires(self, role_codes: Iterable[str]) -> bool: ...

    def require(self, role_codes: Iterable[str], *, mfa: bool) -> None: ...


class ResourceRule(Protocol):
    """Resource-level rule of a module (`policies.py`), for one or more permissions.

    `allows` decides one grant on a loaded resource; `predicate` is the SQL condition of a set of
    grants, joined into the query (INV-4). Both apply the transverse rules of SECURITY_MODEL.md
    §5.4 even for `all` (e.g. drafts readable by their author and guests only, R1).
    """

    @property
    def read_permission(self) -> Permission | None:
        """Permission whose refusal makes the resource invisible (`NOT_FOUND`), if any."""
        ...

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool: ...

    def predicate(
        self, context: TenantContext, grants: frozenset[Grant]
    ) -> ColumnElement[bool]: ...


@dataclass
class PolicyRegistry:
    """Rules registered by the modules at start-up (`register_policies` of their `api.py`)."""

    _rules: dict[Permission, ResourceRule] = field(default_factory=dict)

    def register(self, permissions: Iterable[Permission], rule: ResourceRule) -> None:
        for permission in permissions:
            if permission in self._rules:
                raise ValueError(f"A rule is already registered for {permission}")
            self._rules[permission] = rule

    def rule(self, permission: Permission) -> ResourceRule | None:
        return self._rules.get(permission)


@dataclass(frozen=True, slots=True)
class _Entitlement:
    grants: frozenset[Grant]  # grants usable with the second factor of the context
    blocked: frozenset[str]  # entitled roles that need a second factor the context lacks
    blocked_grants: frozenset[Grant]


class AccessPolicy:
    def __init__(
        self,
        context: TenantContext | None,
        registry: PolicyRegistry,
        second_factor: SecondFactorPolicy,
    ) -> None:
        self.context = require_context(context)
        self._registry = registry
        self._second_factor = second_factor

    # --- Decisions -----------------------------------------------------------------------

    def require(self, permission: Permission, resource: object | None = None) -> None:
        rule = self._registry.rule(permission)
        if resource is not None and rule is not None and rule.read_permission is not None:
            read = rule.read_permission
            if read != permission:
                self._decide(read, resource, refusal=NotFoundError)
        refusal: Callable[[], KimokoError] = _forbidden
        if rule is not None and rule.read_permission == permission and resource is not None:
            refusal = NotFoundError
        self._decide(permission, resource, refusal=refusal)

    def can(self, permission: Permission, resource: object | None = None) -> bool:
        """For display (API-04): ignores the second factor, so the interface still offers the
        action and the API answers `MFA_REQUIRED` (reconnection, E1.6). Never authorises."""
        entitlement = self._entitlement(permission)
        grants = entitlement.grants | entitlement.blocked_grants
        return self._grants_allow(permission, grants, resource)

    def can_map(
        self, actions: Mapping[str, Permission], resource: object | None = None
    ) -> dict[str, bool]:
        return {action: self.can(permission, resource) for action, permission in actions.items()}

    def holds_role(self, roles: Iterable[str]) -> bool:
        """Does the context exercise one of these organisation roles? For decisions taken from
        data (`validation_transition_rule`), after `require`. Same second factor rule (SEC-01):
        `MFA_REQUIRED` when only a blocked role would do."""
        held = self.context.roles & frozenset(roles)
        if self.context.mfa or any(not self._second_factor.requires([role]) for role in held):
            return bool(held)
        if held:
            self._second_factor.require(held, mfa=False)
            raise KimokoError(ErrorCode.MFA_REQUIRED)  # fail closed
        return False

    def filter_query(self, permission: Permission, query: _SelectT) -> _SelectT:
        """`query` restricted to what the context may see, in the same SQL statement (INV-4)."""
        entitlement = self._entitlement(permission)
        grants = entitlement.grants
        if entitlement.blocked_grants - grants:
            # A sensitive role would widen the result: ask for the second factor rather than
            # silently narrowing the list to the other roles (SEC-01).
            self._refuse_second_factor(entitlement)
        rule = self._registry.rule(permission)
        if not grants:
            return query.where(false())
        if rule is not None:
            return query.where(rule.predicate(self.context, grants))
        return query if Grant.ALL in grants else query.where(false())

    # --- Internals -----------------------------------------------------------------------

    def _decide(
        self, permission: Permission, resource: object | None, *, refusal: Callable[[], KimokoError]
    ) -> None:
        entitlement = self._entitlement(permission)
        if self._grants_allow(permission, entitlement.grants, resource):
            return
        if self._grants_allow(permission, entitlement.blocked_grants, resource):
            self._refuse_second_factor(entitlement)
        raise refusal()

    def _grants_allow(
        self, permission: Permission, grants: frozenset[Grant], resource: object | None
    ) -> bool:
        if not grants:
            return False
        rule = self._registry.rule(permission)
        if rule is None:
            return Grant.ALL in grants
        if resource is None:
            # An action on no particular resource: only an unqualified grant applies.
            return Grant.ALL in grants
        return any(rule.allows(self.context, grant, resource) for grant in grants)

    def _entitlement(self, permission: Permission) -> _Entitlement:
        context = self.context
        if context.kind is ContextKind.SYSTEM:
            actor = context.system_actor or ""
            grant = SYSTEM_ACTOR_GRANTS.get(actor, {}).get(permission)
            return _Entitlement(frozenset({grant} if grant else ()), frozenset(), frozenset())
        scopes = _SCOPES_OF_CONTEXT[context.kind]
        held = set(context.roles)
        if context.kind is ContextKind.ORGANIZATION:
            held |= _DOCUMENT_ROLES
        cells = PERMISSION_MATRIX[permission]
        grants: set[Grant] = set()
        blocked: set[str] = set()
        blocked_grants: set[Grant] = set()
        for role in held:
            if ROLE_SCOPES.get(role) not in scopes or role not in cells:
                continue
            if context.mfa or not self._second_factor.requires([role]):
                grants.add(cells[role])
            else:
                blocked.add(role)
                blocked_grants.add(cells[role])
        return _Entitlement(frozenset(grants), frozenset(blocked), frozenset(blocked_grants))

    def _refuse_second_factor(self, entitlement: _Entitlement) -> None:
        self._second_factor.require(entitlement.blocked, mfa=self.context.mfa)
        # The policy must have refused; never fall through to an access (fail closed).
        raise KimokoError(ErrorCode.MFA_REQUIRED)


def _forbidden() -> KimokoError:
    return KimokoError(ErrorCode.FORBIDDEN_ACTION)

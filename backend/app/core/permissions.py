"""Role-based permission matrix for GCG Genesis.

Access levels requested in M5:
- public: no session (only minimal service status endpoints).
- authenticated user: any signed-in account (owns its workspace data).
- admin: owner or admin role; can read server diagnostics and security audits.
- owner: highest level; can manage user roles.

Legacy accounts may still carry the role name ``member``. It is treated as
``user`` and normalized on role updates.
"""

from enum import StrEnum


class Role(StrEnum):
    USER = "user"
    ADMIN = "admin"
    OWNER = "owner"


ROLE_ALIASES: dict[str, Role] = {
    "member": Role.USER,
    "user": Role.USER,
    "admin": Role.ADMIN,
    "owner": Role.OWNER,
}

ROLE_RANK: dict[Role, int] = {Role.USER: 1, Role.ADMIN: 2, Role.OWNER: 3}

ROLE_LABELS: dict[Role, str] = {
    Role.USER: "User",
    Role.ADMIN: "Administrator",
    Role.OWNER: "Workspace owner",
}


class Permission(StrEnum):
    WORKSPACE_ACCESS = "workspace:access"
    SYSTEM_DIAGNOSTICS = "system:diagnostics"
    ADMIN_PANEL = "admin:panel"
    USERS_MANAGE = "users:manage"
    INTEGRATIONS_DRIVE = "integrations:drive"


# Explicit matrix. Public access is not a role: public routes do not require a
# session at all and must never return server hardware or configuration.
PERMISSION_ROLES: dict[Permission, frozenset[Role]] = {
    Permission.WORKSPACE_ACCESS: frozenset({Role.USER, Role.ADMIN, Role.OWNER}),
    Permission.SYSTEM_DIAGNOSTICS: frozenset({Role.ADMIN, Role.OWNER}),
    Permission.ADMIN_PANEL: frozenset({Role.ADMIN, Role.OWNER}),
    Permission.INTEGRATIONS_DRIVE: frozenset({Role.USER, Role.ADMIN, Role.OWNER}),
    Permission.USERS_MANAGE: frozenset({Role.OWNER}),
}


def normalize_role(value: str | None) -> Role:
    key = (value or "").strip().lower()
    return ROLE_ALIASES.get(key, Role.USER)


def role_has_permission(role: str | None, permission: Permission) -> bool:
    return normalize_role(role) in PERMISSION_ROLES[permission]


def is_admin_role(role: str | None) -> bool:
    return role_has_permission(role, Permission.SYSTEM_DIAGNOSTICS)


def role_label(role: str | None) -> str:
    return ROLE_LABELS[normalize_role(role)]

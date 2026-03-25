"""
Role-based permission model — enterprise-grade access control.

Roles:
  admin    → full access to all actions
  operator → execute + read, no admin/system
  developer → execute + debug, no destructive
  viewer   → read-only (list, show, search)
  agent    → AI agent permissions (execute, no dangerous)
"""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Optional, Set
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class Role(str, Enum):
    ADMIN     = "admin"
    OPERATOR  = "operator"
    DEVELOPER = "developer"
    VIEWER    = "viewer"
    AGENT     = "agent"     # AI agent role


ROLE_PERMISSIONS: Dict[Role, Set[str]] = {
    Role.ADMIN: {
        "shell:read", "shell:write", "shell:dangerous", "shell:admin",
        "filesystem:read", "filesystem:write", "filesystem:delete",
        "process:read", "process:kill",
        "network:outbound", "network:admin",
        "plugin:microsoft", "plugin:gmail", "plugin:clio",
        "plugin:salesforce", "plugin:ringcentral",
        "workflow:execute", "workflow:admin",
        "connector:read", "connector:write", "connector:admin",
    },
    Role.OPERATOR: {
        "shell:read", "shell:write",
        "filesystem:read", "filesystem:write",
        "process:read",
        "network:outbound",
        "plugin:microsoft", "plugin:gmail", "plugin:clio",
        "plugin:salesforce", "plugin:ringcentral",
        "workflow:execute",
        "connector:read", "connector:write",
    },
    Role.DEVELOPER: {
        "shell:read", "shell:write", "shell:dangerous",
        "filesystem:read", "filesystem:write",
        "process:read", "process:kill",
        "network:outbound",
        "plugin:microsoft", "plugin:gmail",
        "workflow:execute",
        "connector:read",
    },
    Role.VIEWER: {
        "shell:read",
        "filesystem:read",
        "process:read",
        "connector:read",
    },
    Role.AGENT: {
        "shell:read", "shell:write",
        "filesystem:read", "filesystem:write",
        "process:read",
        "network:outbound",
        "plugin:microsoft", "plugin:gmail", "plugin:clio",
        "plugin:salesforce",
        "workflow:execute",
        "connector:read", "connector:write",
    },
}

# Actions blocked for each role
ROLE_BLOCKED_ACTIONS: Dict[Role, Set[str]] = {
    Role.VIEWER:   {"send_email", "delete_file", "kill_process", "run_shell_command",
                     "schedule_task", "send_notification"},
    Role.AGENT:    {"drop_database", "wipe_disk", "format_disk", "rm_rf"},
    Role.OPERATOR: {"drop_database", "registry_edit", "format_disk"},
    Role.DEVELOPER: {"drop_database", "format_disk"},
    Role.ADMIN:    set(),   # admin can do everything
}


@dataclass
class UserRole:
    user_id:     str
    role:        Role
    extra_perms: Set[str] = field(default_factory=set)
    denied_perms: Set[str] = field(default_factory=set)

    @property
    def permissions(self) -> Set[str]:
        base = ROLE_PERMISSIONS.get(self.role, set()).copy()
        base |= self.extra_perms
        base -= self.denied_perms
        return base

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def can_execute(self, action: str) -> bool:
        blocked = ROLE_BLOCKED_ACTIONS.get(self.role, set())
        return action not in blocked


class RoleManager:
    """Manage user roles and check permissions."""

    def __init__(self):
        self._users: Dict[str, UserRole] = {}
        # Default roles for common user IDs
        self._users["local"]   = UserRole("local",    Role.ADMIN)
        self._users["api_user"] = UserRole("api_user", Role.OPERATOR)
        self._users["ai_agent"] = UserRole("ai_agent", Role.AGENT)

    def assign_role(self, user_id: str, role: Role,
                     extra_perms: Optional[Set[str]] = None) -> UserRole:
        ur = UserRole(user_id=user_id, role=role,
                      extra_perms=extra_perms or set())
        self._users[user_id] = ur
        logger.info("role_assigned", user=user_id, role=role.value)
        return ur

    def get_role(self, user_id: str) -> UserRole:
        return self._users.get(user_id,
               UserRole(user_id=user_id, role=Role.OPERATOR))

    def get_permissions(self, user_id: str) -> Set[str]:
        return self.get_role(user_id).permissions

    def check_permission(self, user_id: str, permission: str) -> bool:
        return self.get_role(user_id).can(permission)

    def check_action(self, user_id: str, action: str) -> bool:
        return self.get_role(user_id).can_execute(action)


_role_manager = RoleManager()


def get_role_manager() -> RoleManager:
    return _role_manager

"""
Plugin manifest validation schema.

Checklist: manifest.py was missing validation schema.
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


VALID_PLATFORMS = {"windows", "linux", "macos"}
VALID_PERMISSIONS = {
    "filesystem:read", "filesystem:write",
    "process:read",    "process:kill",
    "scheduler:write", "notify:send",
    "network:outbound","oauth",
    "shell:read",      "shell:write",
    "plugin:microsoft",
}


class PluginManifestSchema(BaseModel):
    """Validated plugin manifest — all fields type-checked and range-validated."""
    name:        str = Field(..., min_length=1, max_length=64, pattern=r"^[a-z0-9_\-]+$")
    version:     str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    description: str = Field(default="", max_length=512)
    platforms:   List[str] = Field(default_factory=lambda: ["windows", "linux", "macos"])
    commands:    List[str] = Field(default_factory=list)
    permissions: List[str] = Field(default_factory=list)
    requires_auth: bool = False
    enabled:     bool = True
    min_plan:    str  = Field(default="free")  # free|starter|pro|enterprise

    @field_validator("platforms")
    @classmethod
    def validate_platforms(cls, v: List[str]) -> List[str]:
        invalid = set(v) - VALID_PLATFORMS
        if invalid:
            raise ValueError(f"Unknown platforms: {invalid}. Valid: {VALID_PLATFORMS}")
        return v

    @field_validator("permissions")
    @classmethod
    def validate_permissions(cls, v: List[str]) -> List[str]:
        # Allow extra permissions — just warn on unknowns
        unknown = set(v) - VALID_PERMISSIONS
        if unknown:
            import warnings
            warnings.warn(f"Unknown permissions (may not be enforced): {unknown}")
        return v

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        reserved = {"core", "system", "admin", "root", "neuroshell"}
        if v in reserved:
            raise ValueError(f"Plugin name '{v}' is reserved")
        return v

    def validate_command_format(self) -> List[str]:
        """Return list of malformed commands (should be dot-notation or snake_case)."""
        import re
        errors = []
        for cmd in self.commands:
            if not re.match(r"^[a-z][a-z0-9_.]*$", cmd):
                errors.append(f"Invalid command format: '{cmd}' — use dot.notation or snake_case")
        return errors

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PluginManifestSchema":
        return cls(**data)

    @classmethod
    def from_json_file(cls, path: str) -> "PluginManifestSchema":
        import json
        with open(path) as f:
            return cls.from_dict(json.load(f))

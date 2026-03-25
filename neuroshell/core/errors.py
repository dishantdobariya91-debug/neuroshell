"""NeuroShell custom exception hierarchy."""


class NeuroShellError(Exception):
    """Base exception for all NeuroShell errors."""
    def __init__(self, message: str, code: str = "NEUROSHELL_ERROR"):
        super().__init__(message)
        self.message = message
        self.code = code

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}({self.code!r}: {self.message!r})"


# ── Platform ──────────────────────────────────────────────────────────────────

class UnsupportedPlatformError(NeuroShellError):
    def __init__(self, platform: str):
        super().__init__(f"Unsupported platform: {platform}", "UNSUPPORTED_PLATFORM")


class AdapterError(NeuroShellError):
    def __init__(self, message: str):
        super().__init__(message, "ADAPTER_ERROR")


# ── Pipeline ──────────────────────────────────────────────────────────────────

class ParseError(NeuroShellError):
    def __init__(self, message: str):
        super().__init__(message, "PARSE_ERROR")


class PlanningError(NeuroShellError):
    def __init__(self, message: str):
        super().__init__(message, "PLANNING_ERROR")


class ExecutionError(NeuroShellError):
    def __init__(self, message: str):
        super().__init__(message, "EXECUTION_ERROR")


# ── Safety ────────────────────────────────────────────────────────────────────

class PBACDeniedError(NeuroShellError):
    def __init__(self, reason: str = "Permission denied"):
        super().__init__(reason, "PBAC_DENIED")


class PolicyBlockedError(NeuroShellError):
    def __init__(self, reason: str = "Policy blocked this action"):
        super().__init__(reason, "POLICY_BLOCKED")


class NeuroPauseCancelledError(NeuroShellError):
    def __init__(self):
        super().__init__("Execution cancelled during NeuroPause gate", "NEUROPAUSE_CANCELLED")


# ── Auth ──────────────────────────────────────────────────────────────────────

class AuthError(NeuroShellError):
    def __init__(self, message: str = "Authentication failed"):
        super().__init__(message, "AUTH_ERROR")


class TokenExpiredError(AuthError):
    def __init__(self):
        super().__init__("Token has expired")
        self.code = "TOKEN_EXPIRED"


# ── Plugin ────────────────────────────────────────────────────────────────────

class PluginNotFoundError(NeuroShellError):
    def __init__(self, name: str):
        super().__init__(f"Plugin not found: {name}", "PLUGIN_NOT_FOUND")


class PluginLoadError(NeuroShellError):
    def __init__(self, name: str, reason: str):
        super().__init__(f"Failed to load plugin {name!r}: {reason}", "PLUGIN_LOAD_ERROR")


# ── Storage ───────────────────────────────────────────────────────────────────

class StorageError(NeuroShellError):
    def __init__(self, message: str):
        super().__init__(message, "STORAGE_ERROR")


class RecordNotFoundError(StorageError):
    def __init__(self, entity: str, id: str):
        super().__init__(f"{entity} not found: {id}")
        self.code = "NOT_FOUND"

"""Shared enumerations used across the entire NeuroShell system."""

from enum import Enum


class Platform(str, Enum):
    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"
    UNKNOWN = "unknown"


class ExecutionClass(str, Enum):
    """ILP (Intelligent Load Prioritization) classes."""
    FAST = "fast"        # < 1 s  — simple reads, echo, env
    NORMAL = "normal"    # 1-10 s — file ops, process list
    SLOW = "slow"        # > 10 s — network, heavy computation


class ActionCategory(str, Enum):
    FILESYSTEM = "filesystem"
    PROCESS = "process"
    SHELL = "shell"
    SCHEDULER = "scheduler"
    NETWORK = "network"
    MICROSOFT = "microsoft"
    SYSTEM = "system"
    CLIPBOARD = "clipboard"
    NOTIFICATION = "notification"
    SEARCH = "search"
    WEB = "web"
    PYTHON = "python"
    LAUNCHER = "launcher"
    UNKNOWN = "unknown"


class RiskLevel(str, Enum):
    """PBAC risk classification."""
    LOW = "low"           # read-only, non-destructive
    MEDIUM = "medium"     # writes, creates
    HIGH = "high"         # deletes, kills, network writes
    CRITICAL = "critical" # system changes, registry, services


class ExecutionStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    BLOCKED = "blocked"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class AuthProvider(str, Enum):
    LOCAL = "local"
    MICROSOFT = "microsoft"
    GOOGLE = "google"


class PauseReason(str, Enum):
    HIGH_RISK = "high_risk"
    DESTRUCTIVE = "destructive"
    RATE_LIMIT = "rate_limit"
    POLICY = "policy"
    USER_REQUESTED = "user_requested"

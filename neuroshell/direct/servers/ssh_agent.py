"""
SSH agent — run commands on remote Linux servers securely.

Requires: pip install paramiko
"""
from __future__ import annotations
import hashlib
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


# Commands that are always blocked (safety)
BLOCKED_COMMANDS = {
    "rm -rf /", "rm -rf /*", "dd if=/dev/zero",
    "mkfs", ":(){:|:&};:", "chmod 777 -R /",
    "wget http", "curl http",   # network fetch without explicit allowlist
}

# Default allowlist — extend per deployment
DEFAULT_ALLOWED = {
    "systemctl", "service", "ps", "top", "df", "du", "ls", "cat",
    "tail", "grep", "find", "echo", "pwd", "whoami", "hostname",
    "netstat", "ss", "curl --max-time", "nginx", "apache2",
    "journalctl", "dmesg", "free", "uptime", "uname",
}


@dataclass
class SSHResult:
    success:    bool
    command:    str
    stdout:     str = ""
    stderr:     str = ""
    exit_code:  int = 0
    host:       str = ""
    duration_s: float = 0.0
    evidence:   Dict[str, Any] = field(default_factory=dict)


# Hosts approved for automated SSH access — extend in config
DEFAULT_ALLOWED_HOSTS: set = set()   # empty = allow all (dev mode)
                                      # set specific hosts for production

def load_allowed_hosts() -> set:
    """Load host allowlist from config/env."""
    import os
    raw = os.environ.get("SSH_ALLOWED_HOSTS", "")
    return set(h.strip() for h in raw.split(",") if h.strip())


class SSHAgent:
    """
    Execute commands on a remote server via SSH.

    Safety:
      - BLOCKED_COMMANDS always rejected
      - command allowlist (configurable)
      - output truncated to 10KB
    """

    def __init__(
        self,
        host:        str,
        username:    str,
        password:    Optional[str] = None,
        key_path:    Optional[str] = None,
        port:        int = 22,
        timeout:     int = 30,
        allowlist:   Optional[set] = None,
    ):
        self.host       = host
        self.username   = username
        self.password   = password
        self.key_path   = key_path
        self.port       = port
        self.timeout    = timeout
        self.allowlist  = allowlist or DEFAULT_ALLOWED

    def run(self, command: str) -> SSHResult:
        # Host allowlist check
        allowed_hosts = load_allowed_hosts()
        if allowed_hosts and self.host not in allowed_hosts:
            return SSHResult(success=False, command=command, host=self.host,
                              stderr=f"Host '{self.host}' not in SSH_ALLOWED_HOSTS allowlist. "
                                     f"Add it to .env: SSH_ALLOWED_HOSTS={self.host}",
                              exit_code=1)

        # Safety check
        safety = self._check_safety(command)
        if not safety["allowed"]:
            return SSHResult(success=False, command=command, host=self.host,
                              stderr=safety["reason"], exit_code=1)
        try:
            import paramiko
        except ImportError:
            return SSHResult(success=False, command=command, host=self.host,
                              stderr="paramiko not installed. Run: pip install paramiko")

        start = time.monotonic()
        try:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            connect_kwargs: Dict[str, Any] = {
                "hostname": self.host, "port": self.port,
                "username": self.username, "timeout": self.timeout,
            }
            if self.key_path:
                connect_kwargs["key_filename"] = self.key_path
            else:
                connect_kwargs["password"] = self.password

            client.connect(**connect_kwargs)
            _, stdout, stderr = client.exec_command(command, timeout=self.timeout)

            out      = stdout.read().decode("utf-8", errors="ignore")[:10000]
            err      = stderr.read().decode("utf-8", errors="ignore")[:2000]
            exit_code = stdout.channel.recv_exit_status()
            duration  = time.monotonic() - start
            client.close()

            logger.info("ssh_command_executed", host=self.host,
                        command=command[:80], exit_code=exit_code)
            return SSHResult(
                success=exit_code == 0, command=command,
                stdout=out, stderr=err, exit_code=exit_code,
                host=self.host, duration_s=round(duration, 3),
                evidence={
                    "host":      self.host,
                    "user":      self.username,
                    "exit_code": exit_code,
                    "cmd_hash":  hashlib.sha256(command.encode()).hexdigest()[:16],
                },
            )
        except Exception as e:
            return SSHResult(success=False, command=command, host=self.host,
                              stderr=str(e), exit_code=-1,
                              duration_s=round(time.monotonic()-start, 3))

    def run_script(self, script_lines: List[str]) -> List[SSHResult]:
        return [self.run(line) for line in script_lines if line.strip()]

    def _check_safety(self, command: str) -> Dict[str, Any]:
        cmd_lower = command.lower().strip()
        for blocked in BLOCKED_COMMANDS:
            if blocked in cmd_lower:
                return {"allowed": False,
                        "reason": f"Command blocked by safety policy: '{blocked}'"}
        # Check allowlist
        first_word = cmd_lower.split()[0] if cmd_lower.split() else ""
        allowed = any(first_word.startswith(a) or a in first_word
                      for a in self.allowlist)
        if not allowed:
            return {"allowed": False,
                    "reason": f"Command '{first_word}' not in allowlist. "
                              f"Add it to SSH allowlist in policy."}
        return {"allowed": True, "reason": ""}

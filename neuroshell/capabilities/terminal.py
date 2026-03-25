"""
Terminal capability — run commands in any shell or Python.

Supported commands:
  run python code "print('hello world')"
  execute bash command "ls -la"
  run powershell "Get-Process"
  run linux command "df -h"
  run python script "path/to/script.py"
  execute "pip install requests"
  run python "import os; print(os.getcwd())"
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple


class TerminalCapability:
    DEFAULT_TIMEOUT = 30   # seconds
    MAX_OUTPUT      = 8000 # chars

    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        dispatch = {
            # Python
            "run_python":      self._run_python,
            "execute_python":  self._run_python,
            "python":          self._run_python,
            "python_code":     self._run_python,
            # Shell
            "run_shell":       self._run_shell,
            "run_command":     self._run_shell,
            "execute_command": self._run_shell,
            "terminal":        self._run_shell,
            # Platform specific
            "bash":            self._run_bash,
            "powershell":      self._run_powershell,
            "cmd":             self._run_cmd,
            "zsh":             self._run_zsh,
            # Script files
            "run_script":      self._run_script,
            "execute_script":  self._run_script,
            # Pip
            "pip_install":     self._pip_install,
            "install_package": self._pip_install,
        }
        fn = dispatch.get(method, self._run_shell)
        return fn(args)

    # ── Python execution ──────────────────────────────────────────────────────
    def _run_python(self, args: Dict[str, Any]) -> Dict[str, Any]:
        code = args.get("code", args.get("command", args.get("query", "")))
        if not code:
            raise ValueError("Python code is required")

        timeout = int(args.get("timeout", self.DEFAULT_TIMEOUT))

        # Write to temp file for clean execution
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            tmp = f.name

        try:
            start = time.monotonic()
            result = subprocess.run(
                [sys.executable, tmp],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=os.getcwd(),
            )
            duration = time.monotonic() - start
            return {
                "language":    "python",
                "code":        code,
                "stdout":      result.stdout[:self.MAX_OUTPUT],
                "stderr":      result.stderr[:2000],
                "returncode":  result.returncode,
                "success":     result.returncode == 0,
                "duration_s":  round(duration, 3),
                "python_path": sys.executable,
            }
        except subprocess.TimeoutExpired:
            return {"language": "python", "code": code,
                    "error": f"Timed out after {timeout}s", "success": False}
        finally:
            try:
                os.unlink(tmp)
            except Exception:
                pass

    # ── Generic shell (auto-detects platform) ─────────────────────────────────
    def _run_shell(self, args: Dict[str, Any]) -> Dict[str, Any]:
        command = args.get("command", args.get("code", args.get("query", "")))
        if not command:
            raise ValueError("Command is required")

        system = platform.system().lower()

        if system == "windows":
            return self._run_powershell({**args, "command": command})
        elif system == "darwin":
            return self._run_zsh({**args, "command": command})
        else:
            return self._run_bash({**args, "command": command})

    # ── Bash ─────────────────────────────────────────────────────────────────
    def _run_bash(self, args: Dict[str, Any]) -> Dict[str, Any]:
        command = args.get("command", args.get("code", args.get("query", "")))
        timeout = int(args.get("timeout", self.DEFAULT_TIMEOUT))
        bash    = shutil.which("bash") or "/bin/bash"
        return self._exec([bash, "-c", command], timeout, shell_name="bash")

    # ── Zsh (macOS default) ───────────────────────────────────────────────────
    def _run_zsh(self, args: Dict[str, Any]) -> Dict[str, Any]:
        command = args.get("command", args.get("code", args.get("query", "")))
        timeout = int(args.get("timeout", self.DEFAULT_TIMEOUT))
        zsh     = shutil.which("zsh") or "/bin/zsh"
        if not shutil.which("zsh"):
            return self._run_bash(args)  # fallback
        return self._exec([zsh, "-c", command], timeout, shell_name="zsh")

    # ── PowerShell ────────────────────────────────────────────────────────────
    def _run_powershell(self, args: Dict[str, Any]) -> Dict[str, Any]:
        command = args.get("command", args.get("code", args.get("query", "")))
        timeout = int(args.get("timeout", self.DEFAULT_TIMEOUT))
        ps      = (shutil.which("pwsh") or
                   shutil.which("powershell") or
                   r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
        return self._exec(
            [ps, "-NoProfile", "-NonInteractive", "-Command", command],
            timeout, shell_name="powershell"
        )

    # ── CMD ────────────────────────────────────────────────────────────────────
    def _run_cmd(self, args: Dict[str, Any]) -> Dict[str, Any]:
        command = args.get("command", args.get("code", args.get("query", "")))
        timeout = int(args.get("timeout", self.DEFAULT_TIMEOUT))
        return self._exec(["cmd.exe", "/c", command], timeout, shell_name="cmd")

    # ── Run a script file ─────────────────────────────────────────────────────
    def _run_script(self, args: Dict[str, Any]) -> Dict[str, Any]:
        path    = args.get("path", args.get("script", args.get("query", "")))
        timeout = int(args.get("timeout", 120))

        if not os.path.exists(path):
            return {"success": False, "error": f"Script not found: {path}"}

        ext = os.path.splitext(path)[1].lower()

        if ext == ".py":
            return self._exec([sys.executable, path], timeout, "python")
        elif ext in (".sh", ".bash"):
            return self._exec(["bash", path], timeout, "bash")
        elif ext == ".ps1":
            return self._exec(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path],
                timeout, "powershell"
            )
        else:
            return self._run_shell({**args, "command": path})

    # ── pip install ───────────────────────────────────────────────────────────
    def _pip_install(self, args: Dict[str, Any]) -> Dict[str, Any]:
        package = args.get("package", args.get("query", args.get("name", "")))
        if not package:
            raise ValueError("Package name is required")

        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", package],
            capture_output=True, text=True, timeout=120,
        )
        return {
            "package":    package,
            "success":    result.returncode == 0,
            "stdout":     result.stdout[-2000:],
            "stderr":     result.stderr[-500:],
            "returncode": result.returncode,
        }

    # ── Core executor ─────────────────────────────────────────────────────────
    def _exec(self, cmd: List[str], timeout: int,
              shell_name: str = "shell") -> Dict[str, Any]:
        start = time.monotonic()
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=os.getcwd(),
            )
            duration = time.monotonic() - start
            return {
                "shell":      shell_name,
                "command":    " ".join(cmd[-1:]) if len(cmd) > 1 else cmd[0],
                "stdout":     result.stdout[:self.MAX_OUTPUT],
                "stderr":     result.stderr[:2000],
                "returncode": result.returncode,
                "success":    result.returncode == 0,
                "duration_s": round(duration, 3),
            }
        except subprocess.TimeoutExpired:
            return {"shell": shell_name, "success": False,
                    "error": f"Command timed out after {timeout}s"}
        except FileNotFoundError:
            return {"shell": shell_name, "success": False,
                    "error": f"'{shell_name}' not found on this system"}
        except Exception as e:
            return {"shell": shell_name, "success": False, "error": str(e)}

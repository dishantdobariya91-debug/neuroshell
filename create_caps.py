import os

# ── launcher.py ──────────────────────────────────────────────────────────────
launcher = r'''
import os, platform, shutil, subprocess
from typing import Any, Dict

WINDOWS_APPS = {
    "notepad": "notepad.exe", "calculator": "calc.exe",
    "paint": "mspaint.exe", "explorer": "explorer.exe",
    "chrome": "chrome.exe", "firefox": "firefox.exe",
    "edge": "msedge.exe", "vscode": "code.exe", "code": "code.exe",
    "powershell": "powershell.exe", "terminal": "wt.exe",
    "word": "winword.exe", "excel": "excel.exe",
    "spotify": "spotify.exe", "discord": "discord.exe",
    "slack": "slack.exe", "vlc": "vlc.exe", "zoom": "zoom.exe",
    "cmd": "cmd.exe", "obs": "obs64.exe", "notepad++": "notepad++.exe",
}

class LauncherCapability:
    def handle(self, method, args):
        if method == "list_apps":
            return {"apps": list(WINDOWS_APPS.keys()), "count": len(WINDOWS_APPS)}
        return self._launch(args)

    def _launch(self, args):
        name = (args.get("app") or args.get("name") or
                args.get("query") or args.get("app_name") or "").lower().strip()
        if not name:
            raise ValueError("App name required. Example: neuro run \"open chrome\"")
        s = platform.system().lower()
        if s == "windows": return self._windows(name)
        elif s == "darwin": return self._macos(name)
        return self._linux(name)

    def _windows(self, name):
        exe = WINDOWS_APPS.get(name)
        if not exe:
            for k, v in WINDOWS_APPS.items():
                if name in k or k in name:
                    exe = v; break
        if not exe:
            exe = shutil.which(name) or shutil.which(name + ".exe")
        if not exe:
            return {"launched": False, "error": f"App not found: {name}",
                    "tip": f"Try: neuro run \"open notepad\" or \"open chrome\"",
                    "known": list(WINDOWS_APPS.keys())}
        try:
            subprocess.Popen([exe], shell=True)
            return {"launched": True, "app": name, "exe": exe,
                    "message": f"Launched {name}"}
        except Exception as e:
            return {"launched": False, "error": str(e)}

    def _linux(self, name):
        exe = shutil.which(name)
        if exe:
            subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"launched": True, "app": name, "message": f"Launched {name}"}
        return {"launched": False, "error": f"{name} not found",
                "tip": f"sudo apt install {name}"}

    def _macos(self, name):
        try:
            subprocess.Popen(["open", "-a", name.title()])
            return {"launched": True, "app": name, "message": f"Launched {name}"}
        except Exception as e:
            return {"launched": False, "error": str(e)}
'''

# ── terminal.py ───────────────────────────────────────────────────────────────
terminal = r'''
import sys, os, subprocess, tempfile, time, shutil, platform
from typing import Any, Dict

class TerminalCapability:
    def handle(self, method, args):
        dispatch = {
            "run_python": self._python, "python": self._python,
            "execute_python": self._python, "python_code": self._python,
            "bash": self._bash, "run_bash": self._bash,
            "powershell": self._powershell, "run_powershell": self._powershell,
            "zsh": self._zsh, "run_zsh": self._zsh,
            "run_shell": self._shell, "run_command": self._shell,
            "terminal": self._shell, "execute_command": self._shell,
            "pip_install": self._pip, "install_package": self._pip,
            "run_script": self._script, "execute_script": self._script,
        }
        fn = dispatch.get(method, self._shell)
        return fn(args)

    def _python(self, args):
        code = args.get("code") or args.get("command") or args.get("query") or ""
        if not code:
            raise ValueError("Python code required")
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py",
                                         delete=False, encoding="utf-8") as f:
            f.write(code); tmp = f.name
        try:
            t = time.monotonic()
            r = subprocess.run([sys.executable, tmp], capture_output=True,
                               text=True, timeout=30, cwd=os.getcwd())
            return {"shell": "python", "stdout": r.stdout[:5000],
                    "stderr": r.stderr[:1000], "returncode": r.returncode,
                    "success": r.returncode == 0,
                    "duration_s": round(time.monotonic()-t, 3),
                    "python_path": sys.executable}
        except subprocess.TimeoutExpired:
            return {"shell": "python", "success": False,
                    "error": "Timed out after 30s", "stdout": ""}
        finally:
            try: os.unlink(tmp)
            except: pass

    def _shell(self, args):
        s = platform.system().lower()
        if s == "windows": return self._powershell(args)
        elif s == "darwin": return self._zsh(args)
        return self._bash(args)

    def _bash(self, args):
        cmd = args.get("command") or args.get("code") or args.get("query") or ""
        bash = shutil.which("bash") or "/bin/bash"
        return self._exec([bash, "-c", cmd], "bash")

    def _zsh(self, args):
        cmd = args.get("command") or args.get("code") or args.get("query") or ""
        zsh = shutil.which("zsh") or "/bin/zsh"
        if not shutil.which("zsh"):
            return self._bash(args)
        return self._exec([zsh, "-c", cmd], "zsh")

    def _powershell(self, args):
        cmd = args.get("command") or args.get("code") or args.get("query") or ""
        ps = (shutil.which("pwsh") or shutil.which("powershell") or
              r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
        return self._exec(
            [ps, "-NoProfile", "-NonInteractive", "-Command", cmd],
            "powershell")

    def _pip(self, args):
        pkg = args.get("package") or args.get("query") or args.get("name") or ""
        if not pkg:
            raise ValueError("Package name required")
        r = subprocess.run([sys.executable, "-m", "pip", "install", pkg],
                           capture_output=True, text=True, timeout=120)
        return {"package": pkg, "success": r.returncode == 0,
                "stdout": r.stdout[-2000:], "stderr": r.stderr[-500:],
                "returncode": r.returncode}

    def _script(self, args):
        path = args.get("path") or args.get("script") or args.get("query") or ""
        if not os.path.exists(path):
            return {"success": False, "error": f"Script not found: {path}",
                    "shell": "script", "stdout": ""}
        ext = os.path.splitext(path)[1].lower()
        if ext == ".py":
            return self._exec([sys.executable, path], "python")
        if ext in (".sh", ".bash"):
            return self._exec(["bash", path], "bash")
        if ext == ".ps1":
            return self._exec(
                ["powershell", "-NoProfile", "-ExecutionPolicy",
                 "Bypass", "-File", path], "powershell")
        return self._exec([path], "shell")

    def _exec(self, cmd, shell_name):
        t = time.monotonic()
        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=30, cwd=os.getcwd())
            return {"shell": shell_name, "stdout": r.stdout[:5000],
                    "stderr": r.stderr[:1000], "returncode": r.returncode,
                    "success": r.returncode == 0,
                    "duration_s": round(time.monotonic()-t, 3)}
        except subprocess.TimeoutExpired:
            return {"shell": shell_name, "success": False,
                    "error": "Timed out", "stdout": ""}
        except FileNotFoundError:
            return {"shell": shell_name, "success": False,
                    "error": f"{shell_name} not found", "stdout": ""}
        except Exception as e:
            return {"shell": shell_name, "success": False,
                    "error": str(e), "stdout": ""}
'''

# ── search.py ─────────────────────────────────────────────────────────────────
search = r'''
import fnmatch, os, time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

class SearchCapability:
    SKIP = {"node_modules", "__pycache__", "venv", ".git", "System32", "Windows",
            "$Recycle.Bin", "WinSxS"}
    MAX  = 200

    def handle(self, method, args):
        m = {
            "find_files": self._find, "search": self._find,
            "search_files": self._find,
            "find_by_content": self._content,
            "find_by_extension": self._ext,
            "find_recent": self._recent,
            "find_large": self._large,
        }
        return m.get(method, self._find)(args)

    def _find(self, args):
        q = args.get("query") or args.get("name") or args.get("pattern") or "*"
        base = Path(os.path.expanduser(args.get("path") or str(Path.home())))
        if not base.exists():
            base = Path.home()
        pat = q if ("*" in q or q.startswith(".")) else f"*{q}*"
        results = []
        try:
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs
                           if not d.startswith(".") and d not in self.SKIP]
                for f in files:
                    if fnmatch.fnmatch(f.lower(), pat.lower()):
                        fp = Path(root) / f
                        try:
                            results.append({"path": str(fp), "name": f,
                                            "type": "file",
                                            "size": fp.stat().st_size})
                        except Exception:
                            pass
                if len(results) >= self.MAX:
                    break
        except PermissionError:
            pass
        return {"query": q, "path": str(base),
                "count": len(results), "results": results}

    def _content(self, args):
        text = (args.get("text") or args.get("content") or
                args.get("query") or "")
        base = Path(os.path.expanduser(args.get("path") or str(Path.home())))
        exts = {".txt", ".py", ".js", ".ts", ".md", ".json",
                ".csv", ".log", ".yaml", ".toml", ".html", ".css"}
        results = []
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs
                       if not d.startswith(".") and d not in self.SKIP]
            for f in files:
                fp = Path(root) / f
                if fp.suffix.lower() not in exts:
                    continue
                try:
                    c = fp.read_text(encoding="utf-8", errors="ignore")
                    if text.lower() in c.lower():
                        results.append({"path": str(fp), "name": f,
                                        "size": fp.stat().st_size})
                except Exception:
                    pass
            if len(results) >= self.MAX:
                break
        return {"text": text, "count": len(results), "results": results}

    def _ext(self, args):
        ext = args.get("extension") or args.get("ext") or ".txt"
        if not ext.startswith("."):
            ext = f".{ext}"
        return self._find({**args, "query": f"*{ext}"})

    def _recent(self, args):
        hours  = int(args.get("hours") or 24)
        base   = Path(os.path.expanduser(
            args.get("path") or str(Path.home())))
        cutoff = time.time() - hours * 3600
        results = []
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs
                       if not d.startswith(".") and d not in self.SKIP]
            for f in files:
                fp = Path(root) / f
                try:
                    mt = fp.stat().st_mtime
                    if mt >= cutoff:
                        results.append({
                            "path":     str(fp), "name": f,
                            "size":     fp.stat().st_size,
                            "modified": datetime.fromtimestamp(mt).strftime(
                                "%Y-%m-%d %H:%M"),
                        })
                except Exception:
                    pass
            if len(results) >= self.MAX:
                break
        results.sort(key=lambda x: x["modified"], reverse=True)
        return {"since_hours": hours, "count": len(results),
                "results": results[:self.MAX]}

    def _large(self, args):
        mb    = float(args.get("min_mb") or args.get("size_mb") or 100)
        base  = Path(os.path.expanduser(
            args.get("path") or str(Path.home())))
        min_b = int(mb * 1024 * 1024)
        results = []
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs
                       if not d.startswith(".") and d not in self.SKIP]
            for f in files:
                fp = Path(root) / f
                try:
                    s = fp.stat().st_size
                    if s >= min_b:
                        results.append({
                            "path":    str(fp), "name": f,
                            "size_mb": round(s / 1024 / 1024, 2),
                            "size":    s,
                        })
                except Exception:
                    pass
        results.sort(key=lambda x: x["size"], reverse=True)
        return {"min_mb": mb, "count": len(results),
                "results": results[:self.MAX]}
'''

# ── web.py ────────────────────────────────────────────────────────────────────
web = r'''
import os, platform, subprocess, urllib.parse, urllib.request
from typing import Any, Dict

class WebCapability:
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"

    def handle(self, method, args):
        m = {
            "web_search": self._search, "search": self._search,
            "google": self._search, "duckduckgo": self._search,
            "open_browser": self._browser, "open_url": self._browser,
            "fetch_page": self._fetch,
        }
        return m.get(method, self._search)(args)

    def _search(self, args):
        q = (args.get("query") or args.get("search") or
             args.get("text") or "")
        if not q:
            raise ValueError("Search query required")
        burl = f"https://duckduckgo.com/?q={urllib.parse.quote(q)}"
        try:
            enc = urllib.parse.urlencode(
                {"q": q, "format": "json", "no_html": "1",
                 "skip_disambig": "1"})
            req = urllib.request.Request(
                f"https://api.duckduckgo.com/?{enc}",
                headers={"User-Agent": self.UA})
            import json
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.loads(r.read())
            results = []
            if data.get("Answer"):
                results.append({"type": "instant_answer", "title": "Answer",
                                 "snippet": data["Answer"], "url": ""})
            if data.get("AbstractText"):
                results.append({"type": "abstract",
                                 "title": data.get("Heading", q),
                                 "snippet": data["AbstractText"][:400],
                                 "url": data.get("AbstractURL", ""),
                                 "source": data.get("AbstractSource", "")})
            for t in data.get("RelatedTopics", [])[:5]:
                if isinstance(t, dict) and t.get("Text"):
                    results.append({"type": "related",
                                     "title":   t["Text"][:80],
                                     "snippet": t["Text"][:200],
                                     "url":     t.get("FirstURL", "")})
            return {"query": q, "results": results,
                    "count": len(results), "browser_url": burl,
                    "tip": f"Run: neuro run \"open browser {burl}\""}
        except Exception as e:
            gurl = (f"https://www.google.com/search?"
                    f"q={urllib.parse.quote(q)}")
            return {"query": q, "results": [], "count": 0,
                    "browser_url": gurl, "error": str(e),
                    "tip": f"Run: neuro run \"open browser {gurl}\""}

    def _browser(self, args):
        url = (args.get("url") or args.get("query") or
               args.get("text") or "")
        if not url:
            raise ValueError("URL required")
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        s = platform.system().lower()
        try:
            if s == "windows":
                os.startfile(url)
            elif s == "darwin":
                subprocess.Popen(["open", url])
            else:
                subprocess.Popen(["xdg-open", url])
            return {"opened": True, "url": url,
                    "message": f"Opened {url} in browser"}
        except Exception as e:
            return {"opened": False, "url": url, "error": str(e)}

    def _fetch(self, args):
        url = args.get("url") or args.get("query") or ""
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": self.UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read().decode("utf-8", errors="ignore")
            import re
            t = re.sub(r"<script.*?</script>", "", raw, flags=re.DOTALL)
            t = re.sub(r"<style.*?</style>",  "", t,   flags=re.DOTALL)
            t = re.sub(r"<[^>]+>", " ", t)
            t = " ".join(t.split())
            return {"url": url, "preview": t[:1000],
                    "length": len(t)}
        except Exception as e:
            return {"url": url, "error": str(e), "preview": ""}
'''

# Write all files
os.makedirs("neuroshell/capabilities", exist_ok=True)
open("neuroshell/capabilities/launcher.py", "w").write(launcher.strip())
print("launcher.py created")
open("neuroshell/capabilities/terminal.py", "w").write(terminal.strip())
print("terminal.py created")
open("neuroshell/capabilities/search.py",   "w").write(search.strip())
print("search.py created")
open("neuroshell/capabilities/web.py",      "w").write(web.strip())
print("web.py created")
print("\nAll 4 capability files created successfully!")
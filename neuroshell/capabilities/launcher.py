"""
App launcher capability — open apps on Windows, Linux, and macOS.

Supported commands:
  open notepad
  launch chrome
  open calculator
  start vscode
  open terminal
  launch spotify
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple

WINDOWS_APPS = {
    # System tools
    "notepad":       "notepad.exe",
    "calculator":    "calc.exe",
    "calc":          "calc.exe",
    "paint":         "mspaint.exe",
    "explorer":      "explorer.exe",
    "files":         "explorer.exe",
    "task manager":  "taskmgr.exe",
    "taskmgr":       "taskmgr.exe",
    "control panel": "control.exe",
    "registry":      "regedit.exe",
    "cmd":           "cmd.exe",
    "command prompt":"cmd.exe",
    "powershell":    "powershell.exe",
    "terminal":      "wt.exe",
    "windows terminal":"wt.exe",
    "wordpad":       "wordpad.exe",
    "settings":      "ms-settings:",
    "device manager":"devmgmt.msc",
    "disk management":"diskmgmt.msc",
    "event viewer":  "eventvwr.msc",
    "snipping tool": "SnippingTool.exe",
    "screenshot":    "SnippingTool.exe",
    # Browsers
    "chrome":        "chrome.exe",
    "google chrome": "chrome.exe",
    "firefox":       "firefox.exe",
    "edge":          "msedge.exe",
    "microsoft edge":"msedge.exe",
    "brave":         "brave.exe",
    "opera":         "opera.exe",
    # Dev tools
    "vscode":        "code.exe",
    "vs code":       "code.exe",
    "code":          "code.exe",
    "visual studio code": "code.exe",
    "git bash":      "git-bash.exe",
    "git":           "git-bash.exe",
    "python":        "python.exe",
    "jupyter":       "jupyter-lab.exe",
    "anaconda":      "anaconda-navigator.exe",
    "postman":       "Postman.exe",
    "docker":        "Docker Desktop.exe",
    # Office / Microsoft 365
    "word":          "winword.exe",
    "excel":         "excel.exe",
    "powerpoint":    "powerpnt.exe",
    "outlook":       "outlook.exe",
    "teams":         "teams.exe",
    "onenote":       "ONENOTE.EXE",
    "access":        "MSACCESS.EXE",
    # Media
    "vlc":           "vlc.exe",
    "spotify":       "spotify.exe",
    "itunes":        "itunes.exe",
    "windows media player": "wmplayer.exe",
    "groove music":  "mswindowsmusic:",
    "photos":        "ms-photos:",
    "camera":        "microsoft.windows.camera:",
    # Communication
    "discord":       "discord.exe",
    "slack":         "slack.exe",
    "zoom":          "zoom.exe",
    "whatsapp":      "whatsapp.exe",
    "telegram":      "telegram.exe",
    "skype":         "skype.exe",
    # Utilities
    "7zip":          "7zfm.exe",
    "winrar":        "winrar.exe",
    "obs":           "obs64.exe",
    "obs studio":    "obs64.exe",
    "steam":         "steam.exe",
    "epic games":    "EpicGamesLauncher.exe",
    "adobe reader":  "AcroRd32.exe",
}

LINUX_APPS = {
    "terminal":     ["gnome-terminal", "xterm", "konsole", "xfce4-terminal", "bash"],
    "browser":      ["google-chrome", "firefox", "chromium-browser", "chromium"],
    "chrome":       ["google-chrome", "google-chrome-stable"],
    "firefox":      ["firefox"],
    "vscode":       ["code"],
    "code":         ["code"],
    "gedit":        ["gedit"],
    "nautilus":     ["nautilus"],
    "files":        ["nautilus", "thunar", "nemo"],
    "calculator":   ["gnome-calculator", "galculator", "kcalc"],
    "vlc":          ["vlc"],
    "spotify":      ["spotify"],
    "discord":      ["discord"],
    "slack":        ["slack"],
    "python":       ["python3", "python"],
    "jupyter":      ["jupyter-lab", "jupyter"],
    "gimp":         ["gimp"],
    "inkscape":     ["inkscape"],
    "libreoffice":  ["libreoffice"],
}

MACOS_APPS = {
    "safari":       "Safari",
    "chrome":       "Google Chrome",
    "firefox":      "Firefox",
    "terminal":     "Terminal",
    "iterm":        "iTerm",
    "iterm2":       "iTerm",
    "finder":       "Finder",
    "calculator":   "Calculator",
    "calendar":     "Calendar",
    "mail":         "Mail",
    "messages":     "Messages",
    "facetime":     "FaceTime",
    "notes":        "Notes",
    "reminders":    "Reminders",
    "maps":         "Maps",
    "music":        "Music",
    "photos":       "Photos",
    "preview":      "Preview",
    "vscode":       "Visual Studio Code",
    "code":         "Visual Studio Code",
    "xcode":        "Xcode",
    "slack":        "Slack",
    "discord":      "Discord",
    "zoom":         "zoom.us",
    "spotify":      "Spotify",
    "vlc":          "VLC",
    "python":       "Python Launcher",
    "textedit":     "TextEdit",
    "pages":        "Pages",
    "numbers":      "Numbers",
    "keynote":      "Keynote",
    "activity monitor": "Activity Monitor",
    "system preferences": "System Preferences",
    "settings":     "System Preferences",
}


class LauncherCapability:

    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        dispatch = {
            "launch_app":  self._launch_app,
            "open_app":    self._launch_app,
            "start_app":   self._launch_app,
            "list_apps":   self._list_apps,
            "launch":      self._launch_app,
            "open":        self._launch_app,
        }
        fn = dispatch.get(method, self._launch_app)
        return fn(args)

    def _launch_app(self, args: Dict[str, Any]) -> Dict[str, Any]:
        # Try all possible sources for app name
        app_name = (
            args.get("app") or
            args.get("name") or
            args.get("query") or
            args.get("app_name") or
            args.get("target") or
            args.get("application") or
            ""
        )

        # If still empty, try extracting from raw_input
        if not app_name:
            raw = args.get("raw_input", "").lower().strip()
            if raw:
                for prefix in [
                    "open app", "launch app", "start app",
                    "open the", "launch the", "start the",
                    "open", "launch", "start",
                ]:
                    if raw.startswith(prefix):
                        rest = raw[len(prefix):].strip()
                        if rest:
                            app_name = rest.split()[0]
                        break
                if not app_name:
                    # Use entire raw input as last resort
                    app_name = raw.split()[-1] if raw else ""

        app_name = (app_name or "").lower().strip()

        if not app_name:
            return {
                "launched": False,
                "error": "App name not recognized. Try: neuro run \"open chrome\"",
                "tip": "Specify the app name clearly, e.g. 'open notepad' or 'launch chrome'",
                "examples": ["open chrome", "open calculator", "open notepad",
                             "launch vscode", "open spotify"],
            }

        system = platform.system().lower()
        if system == "windows":
            return self._launch_windows(app_name, args)
        elif system == "darwin":
            return self._launch_macos(app_name, args)
        else:
            return self._launch_linux(app_name, args)

    def _launch_windows(self, app_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        # Direct match
        exe = WINDOWS_APPS.get(app_name)

        # Partial match: "chrom" → "chrome"
        if not exe:
            for key, val in WINDOWS_APPS.items():
                if app_name in key or key in app_name:
                    exe = val
                    app_name = key
                    break

        # shutil.which fallback
        if not exe:
            found = shutil.which(app_name) or shutil.which(f"{app_name}.exe")
            if found:
                exe = found

        if not exe:
            return {
                "launched":   False,
                "app":        app_name,
                "error":      f"'{app_name}' not found on Windows",
                "tip":        "Check spelling or install the app first",
                "known_apps": sorted(list(WINDOWS_APPS.keys()))[:20],
            }

        try:
            if exe.startswith("ms-") or exe.endswith(":"):
                subprocess.Popen(f"start {exe}", shell=True)
            elif exe.endswith(".msc"):
                subprocess.Popen(["mmc.exe", exe], shell=True)
            else:
                subprocess.Popen(exe, shell=True)
            return {
                "launched":    True,
                "app":         app_name,
                "executable":  exe,
                "message":     f"✓ Launched {app_name}",
            }
        except Exception as e:
            return {"launched": False, "app": app_name, "error": str(e)}

    def _launch_linux(self, app_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        candidates = LINUX_APPS.get(app_name, [app_name])
        if isinstance(candidates, str):
            candidates = [candidates]

        if app_name not in LINUX_APPS:
            for key, val in LINUX_APPS.items():
                if app_name in key or key in app_name:
                    candidates = val if isinstance(val, list) else [val]
                    break

        for exe in candidates:
            found = shutil.which(exe)
            if found:
                try:
                    subprocess.Popen([found],
                                     stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                    return {"launched": True, "app": app_name, "executable": found,
                            "message": f"✓ Launched {app_name}"}
                except Exception as e:
                    return {"launched": False, "app": app_name, "error": str(e)}

        return {
            "launched": False, "app": app_name,
            "error":    f"'{app_name}' not found — install it first",
            "tip":      f"sudo apt install {app_name}",
        }

    def _launch_macos(self, app_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        mac_app = MACOS_APPS.get(app_name, app_name.title())

        if app_name not in MACOS_APPS:
            for key, val in MACOS_APPS.items():
                if app_name in key or key in app_name:
                    mac_app = val
                    break

        try:
            subprocess.Popen(["open", "-a", mac_app])
            return {"launched": True, "app": app_name, "mac_app": mac_app,
                    "message": f"✓ Launched {mac_app}"}
        except Exception as e:
            return {"launched": False, "app": app_name, "error": str(e),
                    "tip": "Check app name in Applications folder"}

    def _list_apps(self, args: Dict[str, Any]) -> Dict[str, Any]:
        system = platform.system().lower()
        if system == "windows":
            apps = sorted(list(WINDOWS_APPS.keys()))
        elif system == "darwin":
            apps = sorted(list(MACOS_APPS.keys()))
        else:
            apps = sorted(list(LINUX_APPS.keys()))
        return {"platform": system, "apps": apps, "count": len(apps)}

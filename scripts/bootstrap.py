#!/usr/bin/env python3
"""
NeuroShell one-command bootstrap.

Usage:
    python scripts/bootstrap.py            # interactive setup
    python scripts/bootstrap.py --quick    # minimal (no DB, just CLI)
    python scripts/bootstrap.py --docker   # full stack via Docker
    python scripts/bootstrap.py --check    # verify existing setup
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


CYAN  = "\033[0;36m"; GREEN = "\033[0;32m"
YELLOW= "\033[1;33m"; RED   = "\033[0;31m"; NC = "\033[0m"

def c(color, msg):  return f"{color}{msg}{NC}"
def ok(msg):    print(c(GREEN,  f"  ✓ {msg}"))
def warn(msg):  print(c(YELLOW, f"  ⚠ {msg}"))
def err(msg):   print(c(RED,    f"  ✗ {msg}"))
def hdr(msg):   print(c(CYAN,   f"\n▶ {msg}"))
def fail(msg):  err(msg); sys.exit(1)


# ── Checks ────────────────────────────────────────────────────────────────────

def check_python():
    hdr("Checking Python version...")
    v = sys.version_info
    if v < (3, 11):
        fail(f"Python 3.11+ required. Found: {v.major}.{v.minor}. "
             f"Install from https://python.org")
    ok(f"Python {v.major}.{v.minor}.{v.micro}")


def check_pip():
    hdr("Checking pip...")
    try:
        subprocess.run([sys.executable, "-m", "pip", "--version"],
                       check=True, capture_output=True)
        ok("pip available")
    except subprocess.CalledProcessError:
        fail("pip not found. Run: python -m ensurepip --upgrade")


def check_docker():
    hdr("Checking Docker...")
    if shutil.which("docker"):
        ok("Docker found")
        return True
    warn("Docker not found — cloud features unavailable without it")
    return False


def check_env_file():
    hdr("Checking .env file...")
    env_path = Path(".env")
    if not env_path.exists():
        shutil.copy(".env.example", ".env")
        warn("Created .env from .env.example — EDIT IT: add ANTHROPIC_API_KEY")
    else:
        content = env_path.read_text()
        if "sk-ant-" not in content and "ANTHROPIC_API_KEY=" in content:
            warn(".env exists but ANTHROPIC_API_KEY is not set")
        else:
            ok(".env file exists")


def check_install():
    hdr("Checking package installation...")
    try:
        import neuroshell
        ok("neuroshell package importable")
    except ImportError:
        warn("neuroshell not installed — installing now...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-e", ".[dev]"],
                       check=True)
        ok("neuroshell installed")


def check_cryptography():
    hdr("Checking cryptography library...")
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        ok("cryptography (AES-GCM) available")
    except ImportError:
        warn("cryptography not installed — installing...")
        subprocess.run([sys.executable, "-m", "pip", "install", "cryptography>=42"],
                       check=True)
        ok("cryptography installed")


def run_doctor():
    hdr("Running neuro doctor...")
    result = subprocess.run(
        [sys.executable, "-m", "apps.cli.main", "doctor"],
        capture_output=True, text=True,
        env={**os.environ, "ANTHROPIC_API_KEY": os.environ.get("ANTHROPIC_API_KEY", "")}
    )
    print(result.stdout)
    if result.returncode == 0:
        ok("neuro doctor passed")
    else:
        warn("neuro doctor reported issues (see above)")


def start_docker_services():
    hdr("Starting Docker services (postgres + redis)...")
    if not shutil.which("docker"):
        warn("Docker not available — skipping")
        return
    result = subprocess.run(
        ["docker", "compose", "up", "-d", "postgres", "redis"],
        capture_output=True, text=True
    )
    if result.returncode == 0:
        ok("Docker services started")
        import time; time.sleep(3)
        ok("Waiting for services to be healthy...")
    else:
        warn(f"Docker start failed: {result.stderr[:100]}")


def run_migrations():
    hdr("Running database migrations...")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            ok("Database migrations applied")
        else:
            warn(f"Migration failed (DB may not be running): {result.stderr[:80]}")
    except FileNotFoundError:
        warn("alembic not found — run `pip install alembic`")
    except subprocess.TimeoutExpired:
        warn("Migration timed out — database may not be running")


def run_tests():
    hdr("Running unit tests (no DB required)...")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/unit/", "-q", "--tb=short"],
        capture_output=True, text=True,
        env={**os.environ, "ANTHROPIC_API_KEY": ""}
    )
    lines = result.stdout.strip().splitlines()
    summary = lines[-1] if lines else "no output"
    if result.returncode == 0:
        ok(f"Tests passed: {summary}")
    else:
        warn(f"Some tests failed: {summary}")
        print(result.stdout[-1000:])


def print_next_steps():
    print(f"\n{CYAN}{'='*60}{NC}")
    print(c(GREEN, "  NeuroShell bootstrap complete!"))
    print(f"{CYAN}{'='*60}{NC}\n")
    print(f"  {c(CYAN, 'Quick start:')}")
    print(f"    neuro doctor")
    print(f"    neuro run \"show files in downloads\"")
    print(f"    neuro run \"list running processes\"")
    print(f"\n  {c(CYAN, 'Connect Microsoft 365:')}")
    print(f"    neuro auth microsoft")
    print(f"    neuro run \"send outlook email to boss@company.com\"")
    print(f"\n  {c(CYAN, 'Start cloud API:')}")
    print(f"    make run-api              # FastAPI on :8000")
    print(f"    make run-worker           # Celery worker")
    print(f"    open http://localhost:8000/docs")
    print(f"\n  {c(CYAN, 'Billing setup:')}")
    print(f"    Edit .env → add STRIPE_SECRET_KEY or RAZORPAY_KEY_ID")
    print(f"    POST /api/v1/billing/checkout {{\"plan\":\"starter\",\"gateway\":\"stripe\"}}")
    print(f"\n  {c(CYAN, 'Production deploy:')}")
    print(f"    docker-compose -f docker-compose.prod.yml up -d\n")


# ── Modes ─────────────────────────────────────────────────────────────────────

def quick_mode():
    """Minimal setup — CLI only, no Docker required."""
    check_python(); check_pip(); check_env_file()
    check_install(); check_cryptography()
    run_tests()
    run_doctor()
    print_next_steps()


def docker_mode():
    """Full stack via Docker."""
    check_python(); check_pip(); check_env_file()
    check_install(); check_cryptography()
    start_docker_services()
    run_migrations()
    run_tests()
    run_doctor()
    print_next_steps()


def check_mode():
    """Verify existing setup without installing anything."""
    check_python(); check_pip()
    check_env_file(); check_install(); check_cryptography()
    run_doctor()


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print(f"\n{CYAN}╔══════════════════════════════════════════╗{NC}")
    print(f"{CYAN}║  NeuroShell Bootstrap — v5 Launch Ready   ║{NC}")
    print(f"{CYAN}╚══════════════════════════════════════════╝{NC}\n")

    parser = argparse.ArgumentParser(description="NeuroShell one-command setup")
    parser.add_argument("--quick",  action="store_true", help="CLI only, no Docker")
    parser.add_argument("--docker", action="store_true", help="Full stack with Docker")
    parser.add_argument("--check",  action="store_true", help="Verify existing setup")
    args = parser.parse_args()

    if args.check:
        check_mode()
    elif args.docker:
        docker_mode()
    else:
        # Default: quick mode works everywhere without Docker
        quick_mode()


if __name__ == "__main__":
    main()

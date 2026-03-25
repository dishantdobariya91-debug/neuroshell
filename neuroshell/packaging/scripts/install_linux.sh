#!/usr/bin/env bash
# NeuroShell Linux Installer with environment validation
set -euo pipefail

INSTALL_DIR="${INSTALL_DIR:-$HOME/.local/neuroshell}"
BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"
ENV_FILE="$HOME/.neuroshell.env"
MIN_PYTHON_MINOR=11

CYAN='\033[0;36m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
header() { echo -e "${CYAN}▶ $*${NC}"; }
ok()     { echo -e "${GREEN}✓ $*${NC}"; }
warn()   { echo -e "${YELLOW}⚠ $*${NC}"; }
fail()   { echo -e "${RED}✗ $*${NC}"; exit 1; }

echo -e "${CYAN}"
echo "╔══════════════════════════════════════╗"
echo "║    NeuroShell Linux Installer         ║"
echo "╚══════════════════════════════════════╝"
echo -e "${NC}"

# ── Python validation ─────────────────────────────────────────────────────────
header "Checking Python..."
if ! command -v python3 &>/dev/null; then
    fail "Python 3.${MIN_PYTHON_MINOR}+ is required. Install: sudo apt-get install python3.11"
fi
PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PY_MINOR=$(echo "$PY_VER" | cut -d. -f2)
if [ "$PY_MINOR" -lt "$MIN_PYTHON_MINOR" ]; then
    fail "Python 3.${MIN_PYTHON_MINOR}+ required. Found: $PY_VER"
fi
ok "Python $PY_VER"

# ── pip validation ────────────────────────────────────────────────────────────
header "Checking pip..."
if ! python3 -m pip --version &>/dev/null; then
    warn "pip not found — installing..."
    python3 -m ensurepip --upgrade || fail "Could not install pip. Try: sudo apt-get install python3-pip"
fi
ok "pip available"

# ── Disk space check ──────────────────────────────────────────────────────────
header "Checking disk space..."
FREE_MB=$(df -m "$HOME" | awk 'NR==2 {print $4}')
if [ "${FREE_MB:-0}" -lt 200 ]; then
    warn "Less than 200MB free in home directory. Install may fail."
else
    ok "Disk space OK (${FREE_MB}MB free)"
fi

# ── Network connectivity ──────────────────────────────────────────────────────
header "Checking network..."
if ! curl -sf --max-time 5 https://pypi.org/simple/ > /dev/null 2>&1; then
    warn "Cannot reach PyPI. Install may fail if offline."
else
    ok "Network: PyPI reachable"
fi

# ── Install ───────────────────────────────────────────────────────────────────
header "Installing NeuroShell to $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR" "$BIN_DIR"
python3 -m pip install neuroshell --target "$INSTALL_DIR" --upgrade -q || \
    fail "Installation failed. Check network and permissions."
ok "NeuroShell installed"

# ── Wrapper ───────────────────────────────────────────────────────────────────
WRAPPER="$BIN_DIR/neuro"
cat > "$WRAPPER" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$INSTALL_DIR:\$PYTHONPATH"
if [ -f "$HOME/.neuroshell.env" ]; then
    set -a && source "$HOME/.neuroshell.env" && set +a
fi
python3 -m apps.cli.main "\$@"
EOF
chmod +x "$WRAPPER"
ok "Launcher created: $WRAPPER"

# ── PATH ──────────────────────────────────────────────────────────────────────
for RC in "$HOME/.bashrc" "$HOME/.zshrc" "$HOME/.profile"; do
    if [ -f "$RC" ] && ! grep -q "$BIN_DIR" "$RC" 2>/dev/null; then
        echo "export PATH=\"$BIN_DIR:\$PATH\"" >> "$RC"
    fi
done
warn "Restart your terminal or run: export PATH=\"$BIN_DIR:\$PATH\""

# ── .env ──────────────────────────────────────────────────────────────────────
if [ ! -f "$ENV_FILE" ]; then
    cat > "$ENV_FILE" <<EOF
NEUROSHELL_ENV=development
NEUROSHELL_LOG_LEVEL=INFO
ANTHROPIC_API_KEY=
PBAC_ENABLED=true
NEUROPAUSE_ENABLED=true
EOF
    warn "Created $ENV_FILE — edit and add your ANTHROPIC_API_KEY"
fi

# ── Verify installation ───────────────────────────────────────────────────────
header "Verifying installation..."
if PYTHONPATH="$INSTALL_DIR" python3 -c "import neuroshell; print('import ok')" 2>/dev/null; then
    ok "NeuroShell imports successfully"
else
    warn "Import check failed — check $INSTALL_DIR"
fi

echo -e "${GREEN}"
echo "╔══════════════════════════════════════╗"
echo "║  NeuroShell installed successfully!   ║"
echo "╚══════════════════════════════════════╝"
echo -e "${NC}"
echo -e "  Run: ${CYAN}neuro doctor${NC}"
echo -e "  Run: ${CYAN}neuro run \"show files\"${NC}"

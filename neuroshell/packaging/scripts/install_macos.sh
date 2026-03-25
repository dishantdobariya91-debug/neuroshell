#!/usr/bin/env zsh
# NeuroShell macOS Installer
# Usage: bash install_macos.sh

set -euo pipefail

INSTALL_DIR="${INSTALL_DIR:-$HOME/.local/neuroshell}"
BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"
ENV_FILE="$HOME/.neuroshell.env"

header() { print -P "%F{cyan}▶ $*%f"; }
ok()     { print -P "%F{green}✓ $*%f"; }
warn()   { print -P "%F{yellow}⚠ $*%f"; }
fail()   { print -P "%F{red}✗ $*%f"; exit 1; }

print -P "%F{cyan}"
echo "╔══════════════════════════════════════╗"
echo "║    NeuroShell macOS Installer         ║"
echo "╚══════════════════════════════════════╝"
print -P "%f"

# ── Homebrew Python check ─────────────────────────────────────────────────────
header "Checking Python..."
if ! command -v python3 &>/dev/null; then
    warn "Python not found. Installing via Homebrew..."
    if ! command -v brew &>/dev/null; then
        fail "Homebrew required. Install from https://brew.sh"
    fi
    brew install python@3.11
fi

PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
ok "Python $PY_VER"

# ── Install ───────────────────────────────────────────────────────────────────
header "Installing NeuroShell..."
mkdir -p "$INSTALL_DIR" "$BIN_DIR"
python3 -m pip install neuroshell --target "$INSTALL_DIR" --upgrade -q
ok "NeuroShell installed to $INSTALL_DIR"

# ── Launcher ──────────────────────────────────────────────────────────────────
WRAPPER="$BIN_DIR/neuro"
cat > "$WRAPPER" <<EOF
#!/usr/bin/env zsh
PYTHONPATH="$INSTALL_DIR:\$PYTHONPATH" python3 -m apps.cli.main "\$@"
EOF
chmod +x "$WRAPPER"
ok "Created launcher: $WRAPPER"

# ── Shell RC ──────────────────────────────────────────────────────────────────
ZSHRC="$HOME/.zshrc"
if ! grep -q "$BIN_DIR" "$ZSHRC" 2>/dev/null; then
    echo "export PATH=\"$BIN_DIR:\$PATH\"" >> "$ZSHRC"
    warn "Added $BIN_DIR to PATH in .zshrc — restart your terminal"
fi

# ── .env ──────────────────────────────────────────────────────────────────────
if [ ! -f "$ENV_FILE" ]; then
    cat > "$ENV_FILE" <<EOF
NEUROSHELL_ENV=development
NEUROSHELL_LOG_LEVEL=INFO
ANTHROPIC_API_KEY=
PBAC_ENABLED=true
NEUROPAUSE_ENABLED=true
EOF
    warn "Created $ENV_FILE — add your ANTHROPIC_API_KEY"
fi

print -P "%F{green}"
echo "╔══════════════════════════════════════╗"
echo "║  NeuroShell installed successfully!   ║"
echo "╚══════════════════════════════════════╝"
print -P "%f"
echo "  Run: neuro doctor"
echo "  Run: neuro run \"show files\""
echo ""

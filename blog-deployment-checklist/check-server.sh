#!/usr/bin/env bash
# check-server.sh — by chenwinny
# Read-only readiness check before deploying a Halo/WordPress blog.
# It changes NOTHING on the server: it only reads system info and reports PASS/WARN/FAIL.
# Usage:  ./check-server.sh
# Exit code: 0 = ready (warnings allowed), 1 = at least one FAIL.

set -u
FAIL=0

pass() { printf '  [PASS] %s\n' "$1"; }
warn() { printf '  [WARN] %s\n' "$1"; }
fail() { printf '  [FAIL] %s\n' "$1"; FAIL=1; }
info() { printf '  [INFO] %s\n' "$1"; }

echo "== Blog deployment server readiness check =="

# --- OS ---
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  info "OS: ${PRETTY_NAME:-unknown}"
  case "${ID:-}" in
    ubuntu|debian) pass "Debian-family OS (apt-based steps in the checklist apply)" ;;
    *) warn "Non-Debian OS — adapt the checklist package commands" ;;
  esac
else
  warn "Cannot read /etc/os-release"
fi

# --- CPU / RAM ---
CPUS=$(nproc 2>/dev/null || echo "?")
info "CPU cores: $CPUS"
RAM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)
if [ "${RAM_MB:-0}" -ge 1800 ]; then
  pass "RAM: ${RAM_MB} MB (2 GB+ recommended — OK)"
elif [ "${RAM_MB:-0}" -ge 900 ]; then
  warn "RAM: ${RAM_MB} MB — workable for Halo; add swap, WordPress will be tight"
else
  fail "RAM: ${RAM_MB} MB — too small for a Docker blog stack"
fi

# --- Disk ---
DISK_GB=$(df -BG / 2>/dev/null | awk 'NR==2 {gsub("G","",$4); print $4}')
if [ "${DISK_GB:-0}" -ge 10 ]; then
  pass "Free disk on /: ${DISK_GB} GB"
else
  fail "Free disk on /: ${DISK_GB:-?} GB — need at least ~10 GB free"
fi

# --- Ports 80 / 443 free or already serving HTTP(S) ---
for PORT in 80 443; do
  if command -v ss >/dev/null 2>&1 && ss -tln 2>/dev/null | grep -q ":${PORT} "; then
    info "Port ${PORT}: something is already listening (fine if it's your reverse proxy)"
  else
    pass "Port ${PORT}: free for Nginx/Caddy"
  fi
done

# --- Docker ---
if command -v docker >/dev/null 2>&1; then
  if docker info >/dev/null 2>&1; then
    pass "Docker installed and daemon reachable: $(docker --version)"
  else
    warn "Docker installed but daemon not reachable (permissions or service not started)"
  fi
  if docker compose version >/dev/null 2>&1; then
    pass "Docker Compose plugin available"
  else
    warn "Docker Compose plugin missing — install docker-compose-plugin"
  fi
else
  warn "Docker not installed yet — that's step 2 of the checklist"
fi

# --- Tools used later ---
for TOOL in curl git; do
  if command -v "$TOOL" >/dev/null 2>&1; then pass "Tool present: $TOOL"; else warn "Tool missing: $TOOL"; fi
done

echo
if [ "$FAIL" -eq 0 ]; then
  echo "Result: READY (warnings are fine — work through them in the checklist)."
else
  echo "Result: NOT READY — fix the [FAIL] items first."
fi
exit "$FAIL"

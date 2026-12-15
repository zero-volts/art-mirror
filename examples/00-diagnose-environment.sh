#!/usr/bin/env bash
# Read-only diagnostics for Raspberry Pi, run locally or over SSH.
# Does not install packages, capture images or modify the system.

set -u

section() {
    printf '\n=== %s ===\n' "$1"
}

section "Operating system"
if [[ -r /etc/os-release ]]; then
    cat /etc/os-release
else
    printf '/etc/os-release not found (are you running this on Raspberry Pi?).\n'
fi
uname -m
uname -r

section "Raspberry Pi model"
if [[ -r /proc/device-tree/model ]]; then
    tr -d '\000' </proc/device-tree/model
    printf '\n'
else
    printf 'Model is not available at this path.\n'
fi

section "Package architecture"
if command -v dpkg >/dev/null 2>&1; then
    dpkg --print-architecture
else
    printf 'dpkg is not available.\n'
fi

section "Memory"
if command -v free >/dev/null 2>&1; then
    free -h
else
    printf 'free is not available.\n'
fi

section "Graphics environment"
printf 'XDG_SESSION_TYPE=%s\n' "${XDG_SESSION_TYPE:-not set}"
printf 'DISPLAY=%s\n' "${DISPLAY:-not set}"
printf 'WAYLAND_DISPLAY=%s\n' "${WAYLAND_DISPLAY:-not set}"
printf 'Over SSH, these variables may not reflect the HDMI session.\n'
if command -v systemctl >/dev/null 2>&1; then
    systemctl get-default 2>/dev/null || true
fi

section "Python and dependencies"
if command -v python3 >/dev/null 2>&1; then
    python3 --version
    python3 - <<'PYTHON'
import importlib.util
for module in ("cv2", "pygame", "numpy"):
    available = importlib.util.find_spec(module) is not None
    print(f"{module}: {'found (without importing)' if available else 'not found'}")
PYTHON
else
    printf 'Python 3 is not available.\n'
fi

section "Video devices"
if command -v v4l2-ctl >/dev/null 2>&1; then
    v4l2-ctl --list-devices 2>&1 || true
else
    printf 'v4l2-ctl is not installed; it will not be installed automatically.\n'
fi
shopt -s nullglob
nodes=(/dev/video*)
if (( ${#nodes[@]} > 0 )); then
    printf '%s\n' "${nodes[@]}"
else
    printf 'No /dev/video* nodes found.\n'
fi

section "End"
printf 'Diagnostics complete. V4L2 nodes do not prove that a webcam works.\n'

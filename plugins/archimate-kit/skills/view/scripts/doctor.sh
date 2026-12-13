#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
# doctor.sh — can this environment fully run the archimate-kit skill?
#
# A thin wrapper around `archimate-view.py --doctor`, for an environment where
# python3 may be missing or may not start: it says so with exit 2. If python3
# does start, it runs `archimate-view.py --doctor`, with the same output and
# exit code. All checks live there; this file detects nothing of its own.
# POSIX sh, so it also runs under dash.
#
# Exit 0 = fully usable. Exit 1 = usable without the visual check.
# Exit 2 = not usable (no working python3, or a step of the chain fails).

if ! python3 -c 'import sys' >/dev/null 2>&1; then
  echo "== archimate-kit — environment check =="
  echo
  echo "FAIL  python3 is missing — the generator cannot run here."
  echo "      This environment can read the notation rules, but cannot draw a diagram."
  exit 2
fi
case "$0" in
  */*) HERE="${0%/*}" ;;
  *)   HERE="." ;;
esac
exec python3 "$HERE/archimate-view.py" --doctor "$@"

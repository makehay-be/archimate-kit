#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
# install.sh — puts the skill folder where your assistant finds it.
#
# Needed for GitHub Copilot, which reads skill folders straight from disk.
# You do NOT need to run this for Claude Code and Claude Cowork: they install
# through the plugin manifest — see the README.
#
#   ./install.sh              personal install (works in all your projects)
#   ./install.sh <path>       into a specific repo, under .github/skills/
#   ./install.sh --uninstall  remove what this script placed earlier

set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$HERE/plugins/archimate-kit/skills/view"
# Copilot has no plugin namespace: a skill called "view" can clash with other
# skills. So the copy gets the folder and skill name "archimate-view"; the
# Agent Skills standard requires `name` in the frontmatter to match the folder.
NAME="archimate-view"
OLD_NAME="archimate-svg"   # the name up to 0.17.0; --uninstall removes it too

if [ ! -f "$SOURCE/SKILL.md" ]; then
  echo "ERROR   $SOURCE/SKILL.md not found — run this script from the repo."
  exit 2
fi

# Where the assistant looks. The first one that exists wins; if none exists,
# we create ~/.copilot/skills, the path Copilot reads first.
personal_target() {
  for d in "$HOME/.copilot/skills" "$HOME/.agents/skills" "$HOME/.claude/skills"; do
    [ -d "$d" ] && { echo "$d"; return; }
  done
  echo "$HOME/.copilot/skills"
}

place() {
  local target="$1"
  mkdir -p "$target"
  if [ -e "$target/$NAME" ]; then
    echo "WARNING $target/$NAME already exists."
    printf "        Overwrite it? Your own changes will be lost. [y/N] "
    read -r answer
    # j/J too, so that typing `j` out of habit does not silently skip the install
    case "$answer" in
      y|Y|j|J) rm -rf "$target/$NAME" ;;
      *) echo "        Skipped."; return 1 ;;
    esac
  fi
  cp -R "$SOURCE" "$target/$NAME"
  find "$target/$NAME" -name __pycache__ -type d -prune -exec rm -rf {} +
  local skill="$target/$NAME/SKILL.md" tmp
  tmp="$(mktemp)"
  # cat rather than mv: the copy keeps its own file permissions
  sed "s/^name: view\$/name: $NAME/" "$skill" > "$tmp" && cat "$tmp" > "$skill"
  rm -f "$tmp"
  echo "ok      placed in $target/$NAME"
}

uninstall() {
  local removed=0
  for d in "$HOME/.copilot/skills" "$HOME/.agents/skills" "$HOME/.claude/skills"; do
    for n in "$NAME" "$OLD_NAME"; do
      [ -e "$d/$n" ] && { rm -rf "$d/$n"; echo "ok      removed $n from $d"; removed=1; }
    done
  done
  [ "$removed" -eq 0 ] && echo "        Nothing found to remove."
  exit 0
}

case "${1:-}" in
  --uninstall|-r)
    uninstall
    ;;
  -h|--help)
    # from the title line to the last usage line, not by line number: the
    # SPDX header above it must not end up in the help text
    sed -n '/^# install.sh —/,/^#   \.\/install.sh --uninstall/p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  "")
    target="$(personal_target)"
    echo "Personal install — it will work in all your projects."
    place "$target" || exit 1
    ;;
  -*)
    echo "ERROR   unknown option: $1 (see --help)"
    exit 2
    ;;
  *)
    repo="${1%/}"
    [ -d "$repo" ] || { echo "ERROR   folder does not exist: $repo"; exit 2; }
    echo "Repo install in $repo"
    place "$repo/.github/skills" || exit 1
    echo
    echo "        Commit the folder if others who work in the repo should get it too."
    ;;
esac

echo
echo "Check the environment:"
echo "    python3 \"$SOURCE/scripts/archimate-view.py\" --doctor"
echo
echo "Restart your assistant so it loads the new skill."

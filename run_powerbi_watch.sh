#!/bin/zsh
# Fired by launchd whenever ~/Downloads changes (see
# launchd/com.neovarsity.electives.powerbi-watch.plist). Regenerates the
# Power BI elective-completion review list ONLY when a new export appears.
# Review-first: never excludes anyone — that stays `--apply`, run by hand.
cd "$HOME/neovarsity-electives" || exit 1
mkdir -p logs
{
  python3 scripts/powerbi_autorefresh.py
} >> logs/powerbi_watch.log 2>&1

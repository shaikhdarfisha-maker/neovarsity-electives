#!/bin/zsh
# Sheets -> Supabase sync for the roster + graduated-exclusion list.
# Scheduled by launchd (launchd/com.neovarsity.electives.sync.plist). Runs only
# when Supabase is configured; otherwise the scripts no-op. Logs loudly so a
# stale cache can't go unnoticed.
cd "$HOME/neovarsity-electives" || exit 1
mkdir -p logs
{
  echo "==================== $(date) : roster + excluded sync ===================="
  python3 scripts/sync_roster.py
  python3 scripts/sync_excluded.py
  echo "-------------------- done --------------------"
} >> logs/sync.log 2>&1

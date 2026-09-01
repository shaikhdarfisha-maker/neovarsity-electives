#!/bin/zsh
# Daily elective run (LIVE): sends up to GMAIL_DAILY_CAP (200) initial
# invitations + reminders, processes responders, and writes Form Tracking back.
# Scheduled by launchd (see launchd/com.neovarsity.electives.daily.plist).
#
# Intake is the current active intake; update it here when a new intake starts.
INTAKE="Sep26"

cd "$HOME/neovarsity-electives" || exit 1
mkdir -p logs
TODAY="$(date +%F)"
{
  echo "==================== $(date) : intake=$INTAKE today=$TODAY ===================="
  python3 -m modules.elective_runner "$INTAKE" "$TODAY" live
  echo "-------------------- exit $? --------------------"
} >> logs/daily_run.log 2>&1

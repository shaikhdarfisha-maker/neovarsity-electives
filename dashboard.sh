#!/bin/zsh
# Launch the Neovarsity Electives dashboard on port 8502.
# (8501 is used by the contest tool — kept separate on purpose.)
# Usage: ./dashboard.sh   then open http://localhost:8502
cd "$HOME/neovarsity-electives" || exit 1
# Use `python3 -m streamlit` (not the bare `streamlit`): the Google API packages
# are installed under this python3, not Homebrew's python that `streamlit` uses.
python3 -m streamlit run dashboard.py --server.port 8502 "$@"

#!/bin/zsh
# Launch the Neovarsity Electives dashboard on port 8502.
# (8501 is used by the contest tool — kept separate on purpose.)
# Usage: ./dashboard.sh   then open http://localhost:8502
cd "$HOME/neovarsity-electives" || exit 1
streamlit run dashboard.py --server.port 8502 "$@"

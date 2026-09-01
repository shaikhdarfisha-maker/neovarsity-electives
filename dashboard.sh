#!/bin/zsh
# Launch the Neovarsity Electives dashboard.
# Usage: ./dashboard.sh   (then open the Local URL it prints, usually http://localhost:8501)
cd "$HOME/neovarsity-electives" || exit 1
streamlit run dashboard.py "$@"

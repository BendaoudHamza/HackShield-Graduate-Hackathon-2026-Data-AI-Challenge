#!/bin/bash
echo "Lancement de VeriClaim..."
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
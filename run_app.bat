@echo off
echo ====================================================
echo   VeriClaim - Lancement de la plateforme AXA
echo ====================================================

:: 1. Création de l'environnement virtuel s'il n'existe pas
if not exist ".venv" (
    echo [1/3] Creation de l'environnement virtuel...
    python -m venv .venv
)

:: 2. Activation de l'environnement et installation des dépendances
echo [2/3] Installation des dependances...
call .venv\Scripts\activate
pip install -r requirements.txt

:: 3. Lancement de l'interface
echo [3/3] Lancement de l'interface Streamlit...
echo L'interface va s'ouvrir dans votre navigateur.
streamlit run app.py

pause
# VeriClaim - Plateforme d'Arbitrage de Sinistres Automobiles
*HackShield Graduate Hackathon E2 - Équipe [Nom de votre équipe]*

VeriClaim est un prototype de traitement automatisé de sinistres automobiles. Il analyse un dossier (formulaire, devis, image), applique les règles métier de l'assurance (franchise, exclusions), évalue le risque de fraude, et produit une décision traçable via un arbitre sécurisé.

## 🚀 Installation rapide

### Option 1 : Lancement automatique (Recommandé)
**Sous Windows** : Double-cliquez simplement sur le fichier `run_app.bat`. 
*(Cela créera l'environnement virtuel, installera les dépendances et lancera l'interface).*

### Option 2 : Lancement manuel
```bash
# 1. Créer et activer l'environnement virtuel
python -m venv .venv
.venv\Scripts\activate   # Windows
# source .venv/bin/activate  # Mac/Linux

# 2. Installer les dépendances
pip install -r requirements.txt

# 3. Lancer l'interface
streamlit run app.py
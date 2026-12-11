# Rapport et presentation

- `rapport-vericlaim.pdf` : rapport du projet (11 pages). Genere par `python report/make_report.py`.
- `presentation.pdf` : support de soutenance, 11 diapositives (5 a 8 minutes). Genere par `python report/make_slides.py`.

Les deux scripts lisent tous leurs chiffres dans `results/` : aucun n'est recopie a la main.
Le PDF est produit avec Playwright (`pip install playwright && python -m playwright install chromium`) ;
sans Playwright, les scripts ecrivent le fichier HTML, a imprimer en PDF depuis un navigateur.

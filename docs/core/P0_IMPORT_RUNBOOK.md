# P0 — Import idempotent des dossiers officiels

Ce runbook prépare l'import des quatre dossiers officiels sans exposer de
secret. Le script est en mode lecture seule par défaut. Ne passer `--apply`
qu'après validation explicite du dry-run.

## Préparation locale

Depuis le worktree `deepvision-final` :

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test,multimodal-ocr]"
```

MongoDB doit répondre sur `127.0.0.1:27017`. Ne pas démarrer le Compose de ce
worktree tant qu'un autre conteneur occupe déjà ce port.

## Configuration sécurisée du token de revue

Ne pas placer le token dans une commande, un fichier suivi par Git ou un log.
Dans **chaque** terminal serveur, le saisir avec un prompt masqué :

```powershell
$reviewSecret = Read-Host "REVIEW_API_TOKEN" -AsSecureString
$reviewPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($reviewSecret)
try {
  $env:REVIEW_API_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($reviewPtr)
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($reviewPtr)
  Remove-Variable reviewPtr, reviewSecret
}
```

La même valeur doit être saisie dans les terminaux FastAPI et Next.js. Elle
reste limitée à leur environnement de processus et n'est jamais envoyée au
navigateur.

## Lancement proposé — ne pas exécuter pendant la préparation P0

Terminal FastAPI :

```powershell
$env:MONGODB_URI = "mongodb://127.0.0.1:27017"
$env:MONGODB_DB = "deepvision"
$env:UPLOAD_STORAGE_ROOT = "$PWD\var\uploads"
$env:DEEPVISION_AI_ENABLED = "false"
.\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

Terminal Next.js, après la saisie masquée du même token :

```powershell
Set-Location frontend
$env:VERICLAIM_API_URL = "http://127.0.0.1:8000"
$env:REVIEWER_ID = "reviewer-demo"
npm.cmd run dev -- --port 3001
```

## Dry-run obligatoire

```powershell
.\.venv\Scripts\python.exe scripts\import_official_cases.py `
  --base-url http://127.0.0.1:8000 `
  --json
```

Sans `--apply`, seules les routes GET sont appelées. La sortie doit contenir
`"mode": "dry-run"` et `"writes_executed": 0`.

## Import réel — interdit sans nouvelle autorisation

```powershell
.\.venv\Scripts\python.exe scripts\import_official_cases.py `
  --base-url http://127.0.0.1:8000 `
  --apply `
  --json
```

## Vérifications proposées après import autorisé

```powershell
curl.exe -f http://127.0.0.1:8000/api/v1/health
curl.exe -f http://127.0.0.1:8000/api/v1/claims
curl.exe -f http://127.0.0.1:8000/api/v1/claims/CLM-SYN-001/decision
curl.exe -f http://127.0.0.1:8000/api/v1/claims/CLM-SYN-002/fraud-assessment
curl.exe -f http://127.0.0.1:3001/api/review/identity
```

Ne jamais afficher la valeur de `REVIEW_API_TOKEN` dans ces vérifications.

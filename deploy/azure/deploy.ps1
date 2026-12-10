# Deploy VeriClaim to Azure Container Apps (Windows PowerShell, from the repository root):
#   .\deploy\azure\deploy.ps1 -AllowIp <your public IP>      # private: only that IP can open the app
#   .\deploy\azure\deploy.ps1 -Public                        # open to everyone (branch owner's go only)
# Builds the image locally with Docker Desktop, pushes it to a private Azure Container Registry, then
# creates or updates the container app. No secret is written: az uses your own login (az login).
param(
    [string]$ResourceGroup = "vericlaim-rg",
    [string]$Location = "spaincentral",   # Azure for Students allows only some regions
    [string]$App = "vericlaim",
    [string]$Environment = "vericlaim-env",
    [string]$AllowIp = "",
    [switch]$Public,
    [switch]$NoVoice
)
$ErrorActionPreference = "Stop"
function Run([string]$what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }
if (-not $Public -and -not $AllowIp) { throw "Give -AllowIp <your IP> (private) or -Public." }

$repo = (Resolve-Path "$PSScriptRoot\..\..").Path
$stage = Join-Path $env:TEMP "vericlaim-container"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory $stage | Out-Null

# What the app needs at run time. Not copied: .git, .venv, tests, training scripts, datasets, runs,
# runtime, docs, VehiDE images (only data/vehide/README.md is in Git). From eval/ only perturb.py: the
# audit page's degradation tiles read their expectations from it (api/demo.py).
$items = @(
    "vericlaim", "api", "eval\__init__.py", "eval\perturb.py", "web\dist", "contracts", "data", "results",
    "models\damage_yolo11s.pt", "training\classes.json",
    "requirements.txt", "requirements-voice.txt"
)
foreach ($item in $items) {
    $src = Join-Path $repo $item
    if (-not (Test-Path $src)) { throw "Missing: $item" }
    $dst = Join-Path $stage $item
    New-Item -ItemType Directory (Split-Path $dst) -Force | Out-Null
    Copy-Item $src $dst -Recurse -Force
}
# Never ship photos with licence plates (annotated VehiDE copies under results/**/vision/).
Get-ChildItem (Join-Path $stage "results") -Recurse -Include *.jpg, *.jpeg |
    Where-Object { $_.FullName -match "\\vision\\" } | Remove-Item -Force
Copy-Item "$repo\deploy\container\Dockerfile", "$repo\deploy\container\.dockerignore", "$repo\deploy\container\serve_app.py" $stage

# One-time setup (safe to re-run).
az extension add --name containerapp --upgrade --only-show-errors; Run "az extension add"
foreach ($ns in "Microsoft.App", "Microsoft.OperationalInsights", "Microsoft.ContainerRegistry") {
    az provider register --namespace $ns --wait --only-show-errors; Run "az provider register $ns"
}
az group create --name $ResourceGroup --location $Location --only-show-errors | Out-Null; Run "az group create"

# Private registry (Basic). Name must be globally unique: derived from the subscription id.
$sub = (az account show --query id -o tsv); Run "az account show"
$acr = "vericlaim" + ($sub -replace "-", "").Substring(0, 8)
# "list" instead of "show": show fails when the resource does not exist yet (stops Windows PowerShell).
$exists = az acr list --resource-group $ResourceGroup --query "[?name=='$acr'].name" -o tsv; Run "az acr list"
if (-not $exists) {
    az acr create --name $acr --resource-group $ResourceGroup --sku Basic --admin-enabled true --only-show-errors | Out-Null
    Run "az acr create"
}
$server = (az acr show --name $acr --query loginServer -o tsv); Run "az acr show"

# Build locally (Docker Desktop must be running) and push.
$tag = "$server/vericlaim:" + (Get-Date -Format "yyyyMMdd-HHmmss")
$voice = if ($NoVoice) { "0" } else { "1" }
docker build --platform linux/amd64 --build-arg WITH_VOICE=$voice -t $tag $stage; Run "docker build"
az acr login --name $acr; Run "az acr login"
docker push $tag; Run "docker push"

# Create or update the app: 4 vCPU / 8 GiB (consumption maximum), 0 to 1 replica (no cost when idle).
$cred = az acr credential show --name $acr | ConvertFrom-Json; Run "az acr credential show"
$appExists = az containerapp list --resource-group $ResourceGroup --query "[?name=='$App'].name" -o tsv
Run "az containerapp list"
if (-not $appExists) {
    az containerapp up --name $App --resource-group $ResourceGroup --location $Location `
        --environment $Environment --image $tag --ingress external --target-port 8080 `
        --registry-server $server --registry-username $cred.username --registry-password $cred.passwords[0].value
    Run "az containerapp up"   # (az containerapp up does not accept --only-show-errors)
} else {
    az containerapp update --name $App --resource-group $ResourceGroup --image $tag --only-show-errors | Out-Null
    Run "az containerapp update"
}
az containerapp update --name $App --resource-group $ResourceGroup `
    --cpu 4 --memory 8Gi --min-replicas 0 --max-replicas 1 --only-show-errors | Out-Null
Run "az containerapp update (scale)"

if (-not $Public) {
    az containerapp ingress access-restriction set --name $App --resource-group $ResourceGroup `
        --rule-name owner --ip-address "$AllowIp/32" --action Allow --only-show-errors | Out-Null
    Run "az containerapp ingress access-restriction set"
} else {
    $rules = az containerapp ingress access-restriction list --name $App --resource-group $ResourceGroup `
        --query "[?name=='owner'].name" -o tsv
    if ($rules) {
        az containerapp ingress access-restriction remove --name $App --resource-group $ResourceGroup `
            --rule-name owner --only-show-errors | Out-Null
        Run "az containerapp ingress access-restriction remove"
    }
}
$fqdn = az containerapp show --name $App --resource-group $ResourceGroup --query properties.configuration.ingress.fqdn -o tsv
Write-Host "Deployed: https://$fqdn  (private=$(-not $Public))"

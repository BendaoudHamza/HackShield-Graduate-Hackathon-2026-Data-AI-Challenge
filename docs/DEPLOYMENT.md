# Deployment: Azure Container Apps

VeriClaim runs on Azure Container Apps as one container: the FastAPI API, the committed front-end
(`web/dist`), the YOLO11s detector on CPU and, by default, voice (faster-whisper `small`, CPU).
The optional Qwen writer is **off** (`VERICLAIM_LLM=off`): too slow on CPU, research-only licence,
and it never decides anything.

Files: [deploy/container/](../deploy/container) (`Dockerfile`, `serve_app.py`) and
[deploy/azure/deploy.ps1](../deploy/azure/deploy.ps1).

## Budget safety

- **Azure for Students** subscription: 100 USD credit, no credit card. When the credit runs out the
  resources are disabled; nothing is charged.
- The app is capped: 4 vCPU / 8 GiB, `min-replicas 0` (no compute cost when idle; the first request after
  a pause waits for a cold start while torch and YOLO load), `max-replicas 1`.
- Other resources: a Basic container registry (about 5 USD a month) and a Log Analytics workspace.
- Delete everything after the hackathon: `az group delete --name vericlaim-rg`.

## First deployment (Windows PowerShell, from the repository root)

Prerequisites: Azure CLI (`winget install -e --id Microsoft.AzureCLI`) and Docker Desktop running.

```powershell
az login                                          # choose the Azure for Students subscription
(Invoke-RestMethod https://api.ipify.org)         # your public IP
.\deploy\azure\deploy.ps1 -AllowIp <your IP>      # private: only this IP can open the app
```

The script copies only what the app needs into `%TEMP%\vericlaim-container` (no `.git`, `.venv`, tests,
datasets, runtime files or VehiDE photos), builds the image with Docker (the first build takes about
10-15 minutes: CPU torch, ultralytics, faster-whisper and the Whisper model), pushes it to a private
Azure Container Registry and creates the container app in `spaincentral`. It prints the URL at the end.

If Azure refuses the region (`RequestDisallowedByAzure`: Azure for Students limits the allowed regions),
list the allowed ones with
`az policy assignment list --query "[].parameters.listOfAllowedLocations.value"`, delete the resource group
(`az group delete --name vericlaim-rg --yes`) and run it again with `-Location <region>`. On our subscription
the allowed regions were spaincentral, belgiumcentral, polandcentral, italynorth and norwayeast.

**Public link, only when the branch owner says so:** `.\deploy\azure\deploy.ps1 -Public`.
`-NoVoice` builds a smaller image without voice.

## Update after new commits

`git pull --rebase origin BRANCH_Exit-Code`, then run `deploy.ps1` again with the same options: it builds
and pushes a new image and updates the app (a new revision; the previous one stays in the portal).

## Checks after deployment

| Check | Expected |
|---|---|
| `GET /api/health` | `"status": "ok"`, `"vision": {"status": "ready"}` |
| `GET /api/capabilities` | `"voice": true` (false with `-NoVoice`), `"llm": false` |
| CLM-SYN-001 | covered, 1550 EUR |
| CLM-SYN-003 | additional check (fraud review for the handler) |
| CLM-SYN-004 | not covered |

## Limits

- **Nothing persists.** Submitted claims, uploads and the handler audit log live in the container's
  filesystem and are lost at every restart or new revision.
- **Photo demo claims (PHO-\*) need 3 VehiDE photos that are not in Git**, so on this deployment they end
  in human review ("photo missing") unless the photos are added to the staging folder under
  `data/vehide/…` with the plate stamp blurred.
- **Cold start**: with `min-replicas 0`, the first visitor after a pause waits while the model loads.
- **No login.** The client, handler and audit spaces are open to anyone who can reach the app. Keep the
  IP restriction (default) until a public demo mode exists (no uploads of personal photos or voice).
- **CPU only.** YOLO about 0.1-0.3 s per photo; Whisper small a few seconds per clip.
- **Licences**: Ultralytics is AGPL-3.0 (fine for this open prototype); see
  [THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md).

# Start NuExtract3 locally (CPU) with llama.cpp - Windows PowerShell
#   1. Download llama.cpp for Windows: https://github.com/ggml-org/llama.cpp/releases
#      -> llama-<version>-bin-win-cpu-x64.zip  (or ...-win-cuda-...zip if you have an NVIDIA GPU)
#      unzip it into tools\llama\   (so that tools\llama\llama-server.exe exists)
#   2. python scripts\download_models.py --nuextract
#   3. powershell -ExecutionPolicy Bypass -File scripts\start_nuextract.ps1
$root = Split-Path -Parent $PSScriptRoot
$server = Join-Path $root "tools\llama\llama-server.exe"
$model = Join-Path $root "models\nuextract\NuExtract3-Q4_K_M.gguf"
$mmproj = Join-Path $root "models\nuextract\mmproj-NuExtract3-BF16.gguf"
foreach ($f in @($server, $model, $mmproj)) { if (-not (Test-Path $f)) { Write-Error "Missing: $f"; exit 1 } }
$threads = [Math]::Max(2, [Environment]::ProcessorCount - 1)
Write-Host "NuExtract3 -> http://127.0.0.1:8081  (threads=$threads). Keep this window open."
& $server -m $model --mmproj $mmproj --host 127.0.0.1 --port 8081 -c 6144 -b 512 -ub 256 -t $threads -np 1 --jinja --no-webui

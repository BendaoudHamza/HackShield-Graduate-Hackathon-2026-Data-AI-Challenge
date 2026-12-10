#!/usr/bin/env sh
# Start NuExtract3 locally with llama.cpp (Linux/macOS). Build or download llama-server first:
#   pip download --no-binary :all: llama-cpp-python && build vendor/llama.cpp target llama-server, or use a release binary.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SERVER="${LLAMA_SERVER:-$ROOT/tools/llama/llama-server}"
exec "$SERVER" -m "$ROOT/models/nuextract/NuExtract3-Q4_K_M.gguf" --mmproj "$ROOT/models/nuextract/mmproj-NuExtract3-BF16.gguf" \
  --host 127.0.0.1 --port 8081 -c 6144 -b 512 -ub 256 -t "$(nproc 2>/dev/null || echo 4)" -np 1 --jinja --no-webui

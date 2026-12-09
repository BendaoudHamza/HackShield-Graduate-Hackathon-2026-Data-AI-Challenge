# GPU install (training only)

The pipeline itself runs on CPU with `pip install -r requirements.txt`. Training the YOLO damage detector needs the CUDA build of PyTorch, installed **before** the requirements.

Tested on Windows 11, RTX 4060 Laptop (8 GB), NVIDIA driver 621.01, Python 3.11.9.

```powershell
# 1. venv with Python 3.11
python3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip

# 2. CUDA 12.8 PyTorch (this is the command that worked).
#    torchvision is pinned explicitly: without the pin, pip resolved torchvision 0.1.6 (an obsolete 2017 release).
.\.venv\Scripts\python.exe -m pip install torch "torchvision==0.26.0+cu128" --index-url https://download.pytorch.org/whl/cu128

# 3. Everything else, constrained so pip cannot swap in a CPU-only torch
"torch==2.11.0+cu128`ntorchvision==0.26.0+cu128" | Set-Content torch-constraints.txt -Encoding ascii
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -c torch-constraints.txt
Remove-Item torch-constraints.txt

# 4. Check
.\.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())"
# expected: 2.11.0+cu128 12.8 True
```

Verified result: torch 2.11.0+cu128, torchvision 0.26.0+cu128, CUDA 12.8, cuDNN 9.19, ultralytics 8.4.231, NVIDIA GeForce RTX 4060 Laptop GPU, 8.00 GiB VRAM, compute capability 8.9. An fp16 autocast 4096×4096 matmul runs in about 6 ms (about 22.7 TFLOPS).

If `cu128` fails on another machine, try `cu126`, then `cu124`, with the matching torchvision.

The torch wheel is about 3 GB. On a slow connection the install can take close to an hour.

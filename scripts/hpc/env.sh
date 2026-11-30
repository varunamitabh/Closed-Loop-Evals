# Environment for the HPC. Keeps every large file under /orange, because the home folder is
# full: Python, packages, model weights and every cache (D-030). The repo itself can live
# anywhere; on this HPC it is on /blue.
#
# Add one line to ~/.bashrc (adjust the path if the repo moves):
#     source /blue/iruchkin/amitabh.varun/multimodal_wm/Closed-Loop-Evals/scripts/hpc/env.sh

export BIG="${BIG:-/orange/iruchkin/amitabh.varun}"

# uv: the tool, its Python builds and its download cache
export UV_INSTALL_DIR="$BIG/uv-bin"
export UV_PYTHON_INSTALL_DIR="$BIG/uv-python"
export UV_CACHE_DIR="$BIG/.cache/uv"

# Model weights from Hugging Face (free, no account needed for these models)
export HF_HOME="$BIG/hf"

# vLLM: its own Python environment and its compile caches
export VLLM_ENV="$BIG/vllm-env"
export VLLM_CACHE_ROOT="$BIG/.cache/vllm"
export TRITON_CACHE_DIR="$BIG/.cache/triton"
export TORCHINDUCTOR_CACHE_DIR="$BIG/.cache/torchinductor"
export FLASHINFER_WORKSPACE_BASE="$BIG/.cache"
export XDG_CACHE_HOME="$BIG/.cache"   # anything else that follows the standard cache path

# No usage reporting from vLLM or Hugging Face
export VLLM_NO_USAGE_STATS=1
export DO_NOT_TRACK=1
export HF_HUB_DISABLE_TELEMETRY=1

export PATH="$UV_INSTALL_DIR:$PATH"

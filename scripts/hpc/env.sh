# Environment for the HPC. Keeps every large file under /orange, because the home folder is
# full: Python, packages, model weights and every cache (D-030). The repo itself can live
# anywhere; on this HPC it is on /blue.
#
# Add one line to ~/.bashrc (adjust the path if the repo moves):
#     source /blue/iruchkin/amitabh.varun/multimodal_wm/Closed-Loop-Evals/scripts/hpc/env.sh

# Where every large file goes. Set BIG yourself to override it, but note that an old
# "export BIG=..." left in ~/.bashrc also counts as an override; the check below catches one
# pointing somewhere that does not exist.
export BIG="${BIG:-/orange/iruchkin/amitabh.varun}"

if [ ! -d "$BIG" ]; then
  echo "env.sh: BIG is $BIG, which does not exist, so downloads and caches would fail." >&2
  echo "env.sh: remove any 'export BIG=' line from ~/.bashrc, or create that folder." >&2
fi

# uv: the tool, its Python builds and its download cache
export UV_INSTALL_DIR="$BIG/uv-bin"
export UV_PYTHON_INSTALL_DIR="$BIG/uv-python"
export UV_CACHE_DIR="$BIG/.cache/uv"

# Model weights from Hugging Face (free, no account needed for these models)
export HF_HOME="$BIG/hf"

# vLLM: its own Python environment and its compile caches
# Not named VLLM_ENV: vLLM reads every VLLM_* variable as one of its own and warns about
# the ones it does not know.
export HARNESS_VLLM_ENV="$BIG/vllm-env"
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

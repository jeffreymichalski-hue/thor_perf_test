#!/bin/bash
# thor_gpu_setup.sh - put the GPU stress tool on a Jetson Thor: the CUDA compiler and gpu-burn, built in ~/gpu-burn.
# Part of the Thor Stress Test Monitor. It runs ON THE THOR; the monitor's Thor setup copies it there and starts it in a
# terminal, because it asks for the Thor's password (sudo) and its output is worth seeing. By hand, on the Thor:
#     bash thor_gpu_setup.sh            install what is missing and build
#     bash thor_gpu_setup.sh --check    say what is there, change nothing
# It can be run again: what is already there is only checked. It starts no load on the GPU.
# The Thor needs the Internet for this (apt and GitHub); the CUDA packages are a large download.
REPO="https://github.com/wilicc/gpu-burn"
DIR="$HOME/gpu-burn"
say()  { printf '\n\033[1m== %s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31mFAILED: %s\033[0m\n' "$*"; exit 1; }

find_nvcc() {
    command -v nvcc 2>/dev/null && return 0
    ls -d /usr/local/cuda*/bin/nvcc 2>/dev/null | sort -V | tail -1
}

if [ "$1" = "--check" ]; then
    n=$(find_nvcc)
    echo "nvcc=${n:-missing}"
    [ -x "$DIR/gpu_burn" ] && echo "gpu_burn=$DIR/gpu_burn" || echo "gpu_burn=missing"
    [ -n "$n" ] && [ -x "$DIR/gpu_burn" ]
    exit $?
fi

# (gpu-burn's GPU kernel file: compare.ptx in older sources, compare.fatbin in the current ones)
if [ -x "$DIR/gpu_burn" ] && { [ -f "$DIR/compare.ptx" ] || [ -f "$DIR/compare.fatbin" ]; }; then
    say "gpu-burn is already built in $DIR: nothing to do"
    exit 0
fi

say "1 of 4: the build tools (apt)"
sudo systemctl stop packagekit 2>/dev/null
sudo apt-get update || fail "apt-get update did not work. Has the Thor the Internet? (ping -c 2 ports.ubuntu.com)"
sudo apt-get install -y build-essential git || fail "the build tools could not be installed"

say "2 of 4: the CUDA compiler"
NVCC=$(find_nvcc)
if [ -z "$NVCC" ]; then
    # JetPack 7 (CUDA 13) names the toolkit nvidia-cuda-dev; the whole JetPack is the fallback, and a much larger download
    sudo apt-get install -y nvidia-cuda-dev || sudo apt-get install -y nvidia-jetpack || fail "the CUDA toolkit could not be installed (nvidia-cuda-dev, nvidia-jetpack)"
    NVCC=$(find_nvcc)
fi
[ -n "$NVCC" ] || fail "the CUDA compiler (nvcc) is not there after the installation. Look for it:  ls /usr/local/ | grep cuda"
# CUDA is there. If its packages have lost the package that holds them (apt would then delete them at the next "apt autoremove"),
# that package is put back; nothing is downloaded but the small package itself.
if command -v apt-get >/dev/null 2>&1 && apt-get -s autoremove 2>/dev/null | grep -q "^Remv cuda-"; then
    say "CUDA's packages are marked as no longer needed; putting the package nvidia-cuda-dev back so apt keeps them"
    sudo apt-get install -y nvidia-cuda-dev || echo "(that did not work; by hand:  sudo apt-get install -y nvidia-cuda-dev)"
fi
CUDAPATH=$(dirname "$(dirname "$(readlink -f "$NVCC")")")
echo "nvcc: $NVCC   (CUDA in $CUDAPATH)"
"$NVCC" --version | tail -2

say "3 of 4: the gpu-burn source"
if [ -d "$DIR/.git" ]; then
    git -C "$DIR" pull --ff-only || echo "(the source in $DIR could not be updated; building what is there)"
else
    [ -e "$DIR" ] && mv "$DIR" "$DIR.old.$(date +%s)"
    git clone "$REPO" "$DIR" || fail "gpu-burn could not be downloaded from $REPO. Has the Thor the Internet?"
fi
cd "$DIR" || fail "$DIR is not there"

say "4 of 4: building"
build() { make clean >/dev/null 2>&1; make CUDAPATH="$CUDAPATH" "$@" 2>&1 | tee /tmp/gpu_burn_build.log; [ -x ./gpu_burn ] && { [ -f ./compare.ptx ] || [ -f ./compare.fatbin ]; }; }
# the Thor's GPU needs a newer compute level than gpu-burn's default; the levels are tried from the newest down
for level in 110 100 90 87 ""; do
    echo "--- make ${level:+COMPUTE=$level}"
    if build ${level:+COMPUTE=$level}; then BUILT=1; break; fi
    # CUDA 13 changed cuCtxCreate (it takes a parameter block now); the one line of gpu-burn that calls it is brought up to date, once
    if grep -q "cuCtxCreate" /tmp/gpu_burn_build.log && [ ! -f gpu_burn-drv.cpp.orig ] && grep -q "cuCtxCreate(&d_ctx, 0, " gpu_burn-drv.cpp; then
        echo "--- CUDA 13: bringing the cuCtxCreate call in gpu_burn-drv.cpp up to date (the original is kept as gpu_burn-drv.cpp.orig)"
        cp gpu_burn-drv.cpp gpu_burn-drv.cpp.orig
        if grep -q "^template <class T> class GPU_Test" gpu_burn-drv.cpp; then
            sed -i '0,/^template <class T> class GPU_Test/s//static CUctxCreateParams thor_ctx_params = {0};   \/\/ CUDA 13 (Thor Stress Test Monitor)\n&/' gpu_burn-drv.cpp
            sed -i 's/cuCtxCreate(&d_ctx, 0, \([A-Za-z_]*\))/cuCtxCreate(\&d_ctx, \&thor_ctx_params, 0, \1)/' gpu_burn-drv.cpp
        else
            sed -i 's/cuCtxCreate(&d_ctx, 0, \([A-Za-z_]*\))/cuCtxCreate(\&d_ctx, NULL, 0, \1)/' gpu_burn-drv.cpp
        fi
        if build ${level:+COMPUTE=$level}; then BUILT=1; break; fi
    fi
done
[ -n "$BUILT" ] || fail "gpu-burn did not build. The compiler's last words are in /tmp/gpu_burn_build.log on the Thor; send that file to support."

say "gpu-burn is built: $DIR/gpu_burn"
echo "GPU stress and Full stress can run now. Nothing was started on the GPU."
exit 0

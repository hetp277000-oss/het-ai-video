#!/usr/bin/env bash
# Installs the open-source tools on a GitHub runner. Usage: setup.sh llm tts img ffmpeg
set -e
M=$HOME/models; mkdir -p $M
for part in "$@"; do
case $part in
  ffmpeg)
    if ! [ -x /usr/local/bin/ffmpeg ] || ! /usr/local/bin/ffmpeg -hide_banner -filters 2>/dev/null | grep -q subtitles; then
      curl -sL https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz | tar xJ -C /tmp
      sudo cp /tmp/ffmpeg-master-latest-linux64-gpl/bin/ff* /usr/local/bin/
    fi
    mkdir -p fonts
    [ -f fonts/Hind-Bold.ttf ] || curl -sL -o fonts/Hind-Bold.ttf https://github.com/google/fonts/raw/main/ofl/hind/Hind-Bold.ttf
    ;;
  llm)
    if [ "${LLM:-3b}" = "7b" ]; then G=$M/llm7.gguf; U=https://huggingface.co/bartowski/Qwen2.5-7B-Instruct-GGUF/resolve/main/Qwen2.5-7B-Instruct-Q4_K_M.gguf
    else G=$M/llm.gguf; U=https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf; fi
    [ -f $G ] || curl -sL -o $G $U
    if ! [ -d llama ]; then
      curl -sL https://github.com/ggml-org/llama.cpp/releases/download/b13718/llama-b13718-bin-ubuntu-x64.tar.gz | tar xz
      mv llama-b13718 llama 2>/dev/null || mv build/bin llama 2>/dev/null || true
    fi
    SRV=$(find llama -name llama-server -type f | head -1)
    chmod +x "$SRV"
    D=$(dirname "$SRV")
    LD_LIBRARY_PATH=$D nohup "$SRV" -m $G -c 4096 -t $(nproc) --port 8080 -np 1 > llm.log 2>&1 &
    ;;
  tts)
    [ -d piper ] || curl -sL https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz | tar xz
    mkdir -p voices
    for v in hi/hi_IN/pratham/medium/hi_IN-pratham-medium hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium \
             en/en_US/ryan/high/en_US-ryan-high en/en_US/amy/medium/en_US-amy-medium; do
      n=$(basename $v)
      [ -f voices/$n.onnx ] || curl -sL -o voices/$n.onnx https://huggingface.co/rhasspy/piper-voices/resolve/main/$v.onnx
      [ -f voices/$n.onnx.json ] || curl -sL -o voices/$n.onnx.json https://huggingface.co/rhasspy/piper-voices/resolve/main/$v.onnx.json
    done
    ;;
  img)
    pip install -q torch --index-url https://download.pytorch.org/whl/cpu
    pip install -q diffusers transformers accelerate safetensors pillow
    python -c "from huggingface_hub import snapshot_download as s; s('stabilityai/sd-turbo', allow_patterns=['*.json','*.txt','*fp16.safetensors'])"
    ;;
esac
done

#!/bin/zsh
set -eu
cd "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
  uv venv --python 3.12 .venv
  uv pip install --python .venv/bin/python -r requirements.txt
fi
if [[ "${QH_LEXICAL:-0}" != 1 ]]; then
  model_dir="$HOME/.cache/qinghe/bge"
  mkdir -p "$model_dir"
  fetch_model() {
    local file="$model_dir/${1:t}" hash="$2"
    if [[ ! -f "$file" ]]; then
      curl -fsSL --retry 2 "https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781/$1" -o "$file.part"
      echo "$hash  $file.part" | shasum -a 256 -c -
      mv "$file.part" "$file"
    fi
    echo "$hash  $file" | shasum -a 256 -c -
  }
  fetch_model tokenizer.json 48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26
  fetch_model onnx/model_quantized.onnx 15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc
fi
exec .venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port "${QH_PORT:-8765}" --no-access-log --no-proxy-headers

# Reproducing the two-model setup

Run one model on each GPU. A local SSH-forwarded setup and an all-local setup use the same API contract. Obtain model weights and model-specific vision projectors separately under their respective terms. Check package revisions and compatible kernels before loading the models.

## Download the exact files

The pinned revisions below match the four SHA-256 values in [backends.json](../configs/backends.json). The launch commands only need the downloaded files and the two compatible server binaries.

```bash
hf download nahcmon/Inkling-2-Mini-Uncensored-fast-GGUF \
  Inkling-2-Mini-Uncensored-fast.gguf mmproj-Inkling-2-Mini-Q8_0.gguf \
  --revision f4a468f369b501ee7f5c78d39b683b37ca30f7fa --local-dir weights/inkling
hf download kelsey1337/Ternary-Bonsai-2.5-27B-Uncensored-MTP-GGUF \
  Ternary-Bonsai-2.5-27B-Uncensored-PTQ1_0-mtp.gguf \
  --revision ad67f3e0770aefcdac514848ee3595d7edcdf7ad --local-dir weights/bonsai
hf download prism-ml/Ternary-Bonsai-2.5-27B-GGUF \
  Ternary-Bonsai-2.5-27B-mmproj-Q8_0.gguf \
  --revision 28a7093cc25bc151cc2b284c5570f12ce343fdcf --local-dir weights/bonsai
```

[Inkling weights and projector](https://huggingface.co/nahcmon/Inkling-2-Mini-Uncensored-fast-GGUF/tree/f4a468f369b501ee7f5c78d39b683b37ca30f7fa) · [Bonsai weights](https://huggingface.co/kelsey1337/Ternary-Bonsai-2.5-27B-Uncensored-MTP-GGUF/tree/ad67f3e0770aefcdac514848ee3595d7edcdf7ad) · [Bonsai projector](https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF/tree/28a7093cc25bc151cc2b284c5570f12ce343fdcf)

## Start the backends

| GPU | Experiment configuration |
| --- | --- |
| GPU 0 | Inkling 2 Mini Uncensored Fast, llama.cpp fork revision `5adc10d0f7b57a4b6ad77e56b4b55a00c0495dd2`. Q8_0 vision projector, ubatch 512. |
| GPU 1 | Ternary Bonsai 2.5 27B Uncensored PTQ1_0 MTP, PrismML llama.cpp b12232 `f702476`. Q8_0 vision projector, ubatch 256. |
| Both | 98,304 context tokens, one slot, Flash Attention, q4_0 K/V cache, up to 1,024 input tokens per image. |

The primary server in later tests used a local change that raised its graph metadata reserve. To reproduce that setup, check out the recorded Inkling revision, use `git apply --check` with the patch, then apply and rebuild. For its purpose and the observed error see the experiment results. [Inkling Fast revision](https://github.com/nahcmon/inkling-fast-llama.cpp/commit/5adc10d0f7b57a4b6ad77e56b4b55a00c0495dd2) · [PrismML llama.cpp](https://github.com/PrismML-Eng/llama.cpp) · [Graph-reserve patch](../configs/patches/inkling-graph-reserve.patch)

The launcher reads the exact flags, physical GPU indices, model filenames, and environment variable names from [backends.json](../configs/backends.json). Preview either profile before obtaining the weights. To launch, set the six path variables used below, then start one backend in each terminal.

```bash
python3 scripts/run_backend.py inkling-fast --print
python3 scripts/run_backend.py bonsai-27b --print
export INKLING_SERVER=/path/to/inkling/llama-server
export INKLING_WEIGHTS="$PWD/weights/inkling/Inkling-2-Mini-Uncensored-fast.gguf"
export INKLING_PROJECTOR="$PWD/weights/inkling/mmproj-Inkling-2-Mini-Q8_0.gguf"
export BONSAI_SERVER=/path/to/prism/llama-server
export BONSAI_WEIGHTS="$PWD/weights/bonsai/Ternary-Bonsai-2.5-27B-Uncensored-PTQ1_0-mtp.gguf"
export BONSAI_PROJECTOR="$PWD/weights/bonsai/Ternary-Bonsai-2.5-27B-mmproj-Q8_0.gguf"
python3 scripts/run_backend.py inkling-fast
python3 scripts/run_backend.py bonsai-27b
```

The following shell example assumes compatible llama.cpp-style binaries and exact local weight paths. Check the flags against each binary’s `--help`.

```bash
CUDA_VISIBLE_DEVICES=0 "$INKLING_SERVER" -m "$INKLING_WEIGHTS" --mmproj "$INKLING_PROJECTOR" \
  --host 127.0.0.1 --port 8080 --alias inkling-fast --ctx-size 98304 --parallel 1 \
  --n-gpu-layers 99 --flash-attn on --cache-type-k q4_0 --cache-type-v q4_0 \
  --jinja --fit off --image-max-tokens 1024 --ubatch-size 512 --threads 2 --cache-ram 0

CUDA_VISIBLE_DEVICES=1 "$BONSAI_SERVER" -m "$BONSAI_WEIGHTS" --mmproj "$BONSAI_PROJECTOR" \
  --host 127.0.0.1 --port 8081 --alias bonsai-27b --ctx-size 98304 --parallel 1 \
  --n-gpu-layers 99 --flash-attn on --cache-type-k q4_0 --cache-type-v q4_0 \
  --jinja --fit off --image-max-tokens 1024 --ubatch-size 256 --threads 2 --cache-ram 0
```

Run the commands in separate terminals or services. First verify `/props` for both instances. If your configured context differs, use the matching `PAIR_CONTEXT` and client setting. The gateway serializes incoming chat requests because each inference server has one slot. Inside a request, independent tasks and reviews use both inference servers concurrently. Publishing one shared file remains the responsibility of the client-side writer.

Keep source files and example artifacts separate when measuring. Start each run with the same prompt, permitted evidence, context settings, and absence of a previous result in the client workspace. Compare time to first file, time to verified result, phase overlap, technical checks, and a visual rubric. Preserve each candidate outside the workspace so a later execution cannot read it.

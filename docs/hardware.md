# Reproducing the two-model setup

Run one model on each GPU. A local SSH-forwarded setup and an all-local setup use the same API contract. Obtain model weights and model-specific vision projectors separately under their respective terms. Check package revisions and compatible kernels before loading the models.

| GPU | Experiment configuration |
| --- | --- |
| GPU 0 | Inkling 2 Mini Uncensored Fast, llama.cpp fork revision `5adc10d0f7b57a4b6ad77e56b4b55a00c0495dd2`. Q8_0 vision projector, ubatch 512. |
| GPU 1 | Ternary Bonsai 2.5 27B Uncensored PTQ1_0 MTP, PrismML llama.cpp b12232 `f702476`. Q8_0 vision projector, ubatch 256. |
| Both | 98,304 context tokens, one slot, Flash Attention, q4_0 K/V cache, up to 1,024 input tokens per image. |

Reference runtimes: [Inkling Fast llama.cpp fork](https://github.com/nahcmon/inkling-fast-llama.cpp), [PrismML llama.cpp](https://github.com/PrismML-Eng/llama.cpp), [llama.cpp](https://github.com/ggml-org/llama.cpp). The primary server in later tests used a local change that raised its graph metadata reserve. Its purpose and observed error are described in the results.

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

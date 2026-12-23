# Evaluation machine profile

captured: 2026-12-23T08:32:19-03:00

```
Linux nvidia3060 7.3.10-300.fc45.x86_64 #1 SMP PREEMPT_DYNAMIC Sat Dec 19 19:48:28 UTC 2026 x86_64 GNU/Linux

-- cpu
CPU(s):                                  16
Model name:                              11th Gen Intel(R) Core(TM) i7-11700 @ 2.50GHz
CPU(s) scaling MHz:                      91%
CPU max MHz:                             4900,0000
-- mem
               total        used        free      shared  buff/cache   available
Mem:              15          10           0           0           4           4
-- gpu
-- versions
v22.23.4
ollama version is 0.9.0
Python 3.15.3
uv 0.13.14 (x86_64-unknown-linux-gnu)
name, memory.total [MiB]
NVIDIA GeForce RTX 3060, 12288 MiB
```

note: only 15 GiB RAM total (≈4-5 GiB free at capture) — memory is the binding constraint alongside the 12 GiB VRAM RTX 3060.

## GPU offload verification (T009, 2026-12-23)

llm-host + Qwen2.5-14B-Instruct Q4_K_M (8.99 GB): `gpuLayers: "auto"` via Vulkan on the RTX 3060 12 GB — Vulkan compute
buffers reserved (337 MiB compute + host visible), first request incl. model load 70 s, generation correct.
Ollama arm: 10.5 GiB VRAM in use with qwen2.5:14b-instruct loaded (nvidia-smi during arm A runs) — both arms GPU-resident
on the same hardware, so neither side is CPU-penalised.

## Vulkan offload constraint (arm B, discovered during evaluation)

The host's only GPU backend is **Vulkan** (`gpu/libggml-vulkan.so` — no CUDA backend ships in causerie's native build).
On this RTX 3060 the Vulkan device reports `rebar: 0` (Resizable BAR disabled): device-memory allocations fail beyond
~1 GiB (`failed to allocate Vulkan0 buffer of size 621367296` in the host log), so llama.cpp falls back:
`load_tensors: offloaded 3/49 layers to GPU` — the 14B runs ~95% on CPU in arm B.

Contrast with the incumbent arm: ollama uses **CUDA** (unaffected by the ReBAR constraint) and holds the full
qwen2.5:14b in VRAM (10.5 GiB). Consequence for the comparison: quality scores are unaffected (same weights either
way — CPU vs GPU is bit-noise, not capability), but arm B wall times are CPU-bound and not representative of what
the host could do with a CUDA backend or ReBAR-enabled Vulkan. This asymmetry is itself a deployment answer (Q9).

## Deviation: arm B/C model changed 14B → 7B (2026-12-23, mid-evaluation)

The planned arm B shared model was Qwen2.5-**14B** Q4_K_M. With Vulkan limited to 3/49 offloaded layers (above),
CPU inference of the 14B blew memory: weights ~9 GiB + 16k-context KV (~3 GiB anonymous) on a 15.8 GiB machine with a
~6 GiB desktop/system baseline filled swap completely (8191/8191 MiB) and inference degraded to ~20% of one core —
arm B statistics produced zero cases in 15 minutes. Not viable.

**Decision**: arms B and C both use Qwen2.5-**7B**-Instruct Q4_K_M — byte-identical GGUF on both sides (the same
downloaded file serves llm-host directly and was registered in ollama via `ollama create`). Validity reasoning:

1. These eval suites exercise only the planner alias (`local-planner`) — arm A's per-alias routing never differs
   within a case; the B-vs-C controlled pair isolates transport/grammar, which is the mechanism under evaluation.
2. The measured arm-A noise floor (means 0.725 vs 0.950 across repeats) dwarfs any plausible quality delta from
   model size for the transport question.
3. Arm A remains the as-deployed reference (14b planner); B-vs-A is read as reference-quality context, not as a
   controlled comparison — documented here rather than hidden.
4. The per-alias/shared-model question (Q2) is not answerable by planner-only evals at ANY size; it needs an
   end-to-end run (added as task T032: `agent-fabric run` on examples/notes per backend).

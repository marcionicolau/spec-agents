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

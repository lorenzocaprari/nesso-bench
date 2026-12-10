# MCP session probe

> **Development only, not a published result.** Report only: no pass bar, no model.

Server version: 0.4.0+g866aff99ff2f. Binary: nesso. Queries (dev split): appchild_sym (bgl.jsonl), hard_para_06 (hard.jsonl).
Machine: Linux, 4 CPUs, Intel(R) Xeon(R) Processor @ 2.10GHz. Passes: 3. Run on a quiet machine; a shared machine's timings are noisy.

## 100k: BGL_loghub2_4100001_100000.log

Index build (not part of the session time): 8.166 s.

| step | tool | kind | resident s | fresh s | ratio | identical | peak RSS resident MB | peak RSS fresh MB |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| a | grep | first | 3.251 | 2.966 | 1.10 | yes | 256.6 | 256.4 |
| b | grep | exact_repeat | 2.609 | 3.193 | 0.82 | yes | 261.5 | 256.2 |
| c | grep | near_repeat (query) | 2.449 | 3.248 | 0.75 | yes | 261.5 | 255.8 |
| d | grep | near_repeat (top_k) | 2.704 | 2.941 | 0.92 | yes | 261.5 | 257.0 |
| e | grep | near_repeat (mode) | 2.614 | 3.024 | 0.86 | yes | 261.5 | 257.0 |
| f | grep | near_repeat (mode) | 1.911 | 1.960 | 0.98 | yes | 284.6 | 251.2 |
| g | grep | skipped | - | - | - | - | - | - |
| h | grep | exact_repeat | 2.655 | 3.427 | 0.77 | yes | 284.6 | 256.5 |
| i | search | near_repeat (tool) | 0.319 | 0.468 | 0.68 | yes | 284.6 | 138.8 |
| j | search | exact_repeat | 0.341 | 0.570 | 0.60 | yes | 284.6 | 139.2 |
| k | search | near_repeat (query) | 0.291 | 0.517 | 0.56 | yes | 284.6 | 138.8 |

Totals: call seconds resident 18.839 vs fresh 22.504; session seconds resident 18.913 vs the sum of fresh process seconds 23.081; max peak RSS resident 284.6 MB, fresh 257.0 MB; every result identical: yes.

## 1m: BGL_loghub2_3200001_1000000.log

Index build (not part of the session time): 38.375 s.

| step | tool | kind | resident s | fresh s | ratio | identical | peak RSS resident MB | peak RSS fresh MB |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| a | grep | first | 20.194 | 18.696 | 1.08 | yes | 913.1 | 912.7 |
| b | grep | exact_repeat | 18.733 | 18.710 | 1.00 | yes | 924.0 | 913.8 |
| c | grep | near_repeat (query) | 16.905 | 19.772 | 0.85 | yes | 924.0 | 912.0 |
| d | grep | near_repeat (top_k) | 17.875 | 20.280 | 0.88 | yes | 1030.7 | 913.3 |
| e | grep | near_repeat (mode) | 17.488 | 20.080 | 0.87 | yes | 1030.7 | 913.3 |
| f | grep | near_repeat (mode) | 10.924 | 12.644 | 0.86 | yes | 1160.5 | 915.0 |
| g | grep | skipped | - | - | - | - | - | - |
| h | grep | exact_repeat | 16.877 | 18.825 | 0.90 | yes | 1160.5 | 912.9 |
| i | search | near_repeat (tool) | 2.387 | 2.977 | 0.80 | yes | 1160.5 | 747.3 |
| j | search | exact_repeat | 2.532 | 2.900 | 0.87 | yes | 1160.5 | 747.7 |
| k | search | near_repeat (query) | 2.593 | 3.347 | 0.77 | yes | 1160.5 | 747.2 |

Totals: call seconds resident 124.949 vs fresh 145.377; session seconds resident 125.025 vs the sum of fresh process seconds 146.272; max peak RSS resident 1160.5 MB, fresh 915.0 MB; every result identical: yes.

## How to read

Each row is one tool call of the scripted sequence. "resident s" is the wall time of the call inside one `nesso mcp` process that ran the whole sequence; "fresh s" is the same call in a new process (the call only, not the process start). "ratio" is resident divided by fresh. "kind" says how the call relates to the calls before it. Timings depend on the machine and are one pass unless --repeats is set (the table then shows the median); "identical" compares the sha256 of the result texts of the two modes.

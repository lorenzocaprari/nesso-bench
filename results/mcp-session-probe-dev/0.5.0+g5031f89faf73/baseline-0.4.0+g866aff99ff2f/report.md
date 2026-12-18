# MCP session probe

> **Development only, not a published result.** Report only: no pass bar, no model.

Server version: 0.4.0+g866aff99ff2f. Binary: nesso-base. Queries (dev split): appchild_sym (bgl.jsonl), hard_para_06 (hard.jsonl).
Machine: Linux, 4 CPUs, Intel(R) Xeon(R) Processor @ 2.30GHz. Passes: 3. Run on a quiet machine; a shared machine's timings are noisy.

## 100k: BGL_loghub2_4100001_100000.log

Index build (not part of the session time): 2.821 s.

| step | tool | kind | resident s | fresh s | ratio | identical | peak RSS resident MB | peak RSS fresh MB |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| a | grep | first | 1.320 | 1.504 | 0.88 | yes | 252.9 | 253.8 |
| b | grep | exact_repeat | 1.046 | 1.310 | 0.80 | yes | 272.4 | 254.1 |
| c | grep | near_repeat (query) | 1.035 | 1.349 | 0.77 | yes | 279.2 | 254.1 |
| d | grep | near_repeat (top_k) | 0.992 | 1.315 | 0.75 | yes | 279.2 | 254.5 |
| e | grep | near_repeat (mode) | 0.992 | 1.334 | 0.74 | yes | 279.2 | 254.7 |
| f | grep | near_repeat (mode) | 0.846 | 1.109 | 0.76 | yes | 279.2 | 251.8 |
| g | grep | skipped | - | - | - | - | - | - |
| h | grep | exact_repeat | 1.018 | 1.291 | 0.79 | yes | 294.7 | 254.0 |
| i | search | near_repeat (tool) | 0.172 | 0.264 | 0.65 | yes | 294.7 | 139.5 |
| j | search | exact_repeat | 0.179 | 0.261 | 0.69 | yes | 294.7 | 139.2 |
| k | search | near_repeat (query) | 0.179 | 0.265 | 0.67 | yes | 294.7 | 139.4 |

Totals: call seconds resident 7.798 vs fresh 10.136; session seconds resident 7.870 vs the sum of fresh process seconds 10.474; max peak RSS resident 294.7 MB, fresh 254.7 MB; every result identical: yes.

## 1m: BGL_loghub2_3200001_1000000.log

Index build (not part of the session time): 19.629 s.

| step | tool | kind | resident s | fresh s | ratio | identical | peak RSS resident MB | peak RSS fresh MB |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| a | grep | first | 8.198 | 8.587 | 0.95 | yes | 884.7 | 883.4 |
| b | grep | exact_repeat | 7.803 | 8.213 | 0.95 | yes | 903.9 | 882.3 |
| c | grep | near_repeat (query) | 8.295 | 8.019 | 1.03 | yes | 1017.8 | 881.7 |
| d | grep | near_repeat (top_k) | 7.914 | 8.338 | 0.95 | yes | 1017.8 | 882.3 |
| e | grep | near_repeat (mode) | 7.609 | 7.900 | 0.96 | yes | 1019.7 | 883.9 |
| f | grep | near_repeat (mode) | 5.621 | 5.924 | 0.95 | yes | 1019.7 | 914.9 |
| g | grep | skipped | - | - | - | - | - | - |
| h | grep | exact_repeat | 8.141 | 8.402 | 0.97 | yes | 1019.7 | 882.2 |
| i | search | near_repeat (tool) | 1.589 | 1.781 | 0.89 | yes | 1019.7 | 747.7 |
| j | search | exact_repeat | 1.576 | 1.764 | 0.89 | yes | 1019.7 | 748.1 |
| k | search | near_repeat (query) | 1.639 | 1.813 | 0.90 | yes | 1019.7 | 748.0 |

Totals: call seconds resident 58.338 vs fresh 61.399; session seconds resident 58.409 vs the sum of fresh process seconds 62.080; max peak RSS resident 1019.7 MB, fresh 914.9 MB; every result identical: yes.

## How to read

Each row is one tool call of the scripted sequence. "resident s" is the wall time of the call inside one `nesso mcp` process that ran the whole sequence; "fresh s" is the same call in a new process (the call only, not the process start). "ratio" is resident divided by fresh. "kind" says how the call relates to the calls before it. Timings depend on the machine and are one pass unless --repeats is set (the table then shows the median); "identical" compares the sha256 of the result texts of the two modes.

# MCP session probe

> **Development only, not a published result.** Report only: no pass bar, no model.

Server version: 0.5.0+g5031f89faf73. Binary: nesso. Queries (dev split): appchild_sym (bgl.jsonl), hard_para_06 (hard.jsonl).
Machine: Linux, 4 CPUs, Intel(R) Xeon(R) Processor @ 2.30GHz. Passes: 3. Run on a quiet machine; a shared machine's timings are noisy.

## 100k: BGL_loghub2_4100001_100000.log

Index build (not part of the session time): 2.641 s.

| step | tool | kind | resident s | fresh s | ratio | identical | peak RSS resident MB | peak RSS fresh MB |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| a | grep | first | 1.162 | 1.277 | 0.91 | yes | 240.4 | 240.0 |
| b | grep | exact_repeat | 0.784 | 1.272 | 0.62 | yes | 274.5 | 240.1 |
| c | grep | near_repeat (query) | 0.837 | 1.201 | 0.70 | yes | 274.5 | 240.3 |
| d | grep | near_repeat (top_k) | 0.799 | 1.336 | 0.60 | yes | 274.6 | 239.9 |
| e | grep | near_repeat (mode) | 0.460 | 0.545 | 0.84 | yes | 275.9 | 72.4 |
| f | grep | near_repeat (mode) | 0.843 | 1.333 | 0.63 | yes | 275.9 | 250.7 |
| g | grep | skipped | - | - | - | - | - | - |
| h | grep | exact_repeat | 0.822 | 1.306 | 0.63 | yes | 278.0 | 240.7 |
| i | search | near_repeat (tool) | 0.185 | 0.364 | 0.51 | yes | 278.0 | 141.2 |
| j | search | exact_repeat | 0.172 | 0.359 | 0.48 | yes | 278.0 | 141.3 |
| k | search | near_repeat (query) | 0.189 | 0.274 | 0.69 | yes | 278.0 | 141.2 |

Totals: call seconds resident 6.452 vs fresh 10.016; session seconds resident 6.522 vs the sum of fresh process seconds 10.449; max peak RSS resident 278.0 MB, fresh 250.7 MB; every result identical: yes.

## 1m: BGL_loghub2_3200001_1000000.log

Index build (not part of the session time): 19.115 s.

| step | tool | kind | resident s | fresh s | ratio | identical | peak RSS resident MB | peak RSS fresh MB |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| a | grep | first | 6.093 | 6.375 | 0.96 | yes | 749.4 | 750.8 |
| b | grep | exact_repeat | 5.967 | 5.726 | 1.04 | yes | 854.1 | 749.0 |
| c | grep | near_repeat (query) | 6.026 | 6.822 | 0.88 | yes | 854.1 | 750.5 |
| d | grep | near_repeat (top_k) | 5.717 | 6.459 | 0.89 | yes | 854.1 | 750.5 |
| e | grep | near_repeat (mode) | 4.698 | 5.873 | 0.80 | yes | 861.4 | 580.2 |
| f | grep | near_repeat (mode) | 5.470 | 5.688 | 0.96 | yes | 891.6 | 887.3 |
| g | grep | skipped | - | - | - | - | - | - |
| h | grep | exact_repeat | 5.983 | 6.256 | 0.96 | yes | 911.1 | 751.2 |
| i | search | near_repeat (tool) | 1.548 | 1.779 | 0.87 | yes | 911.1 | 749.8 |
| j | search | exact_repeat | 1.580 | 1.780 | 0.89 | yes | 911.1 | 749.8 |
| k | search | near_repeat (query) | 1.901 | 1.946 | 0.98 | yes | 911.1 | 749.7 |

Totals: call seconds resident 45.228 vs fresh 49.327; session seconds resident 45.298 vs the sum of fresh process seconds 50.008; max peak RSS resident 911.1 MB, fresh 887.3 MB; every result identical: yes.

## How to read

Each row is one tool call of the scripted sequence. "resident s" is the wall time of the call inside one `nesso mcp` process that ran the whole sequence; "fresh s" is the same call in a new process (the call only, not the process start). "ratio" is resident divided by fresh. "kind" says how the call relates to the calls before it. Timings depend on the machine and are one pass unless --repeats is set (the table then shows the median); "identical" compares the sha256 of the result texts of the two modes.

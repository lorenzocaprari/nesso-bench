### Speed and memory (development only, machine-dependent)

nesso, BM25 and grep ran in this one job on this one runner, so the ratios are comparable across engines; absolute numbers are not comparable across runners or days. Nothing here gates the job.

nesso mode `auto`, NESSO_THREADS=1, 3 repeats (median, min-max in parentheses), 4 CPUs, AMD EPYC 7763 64-Core Processor.

#### bgl-needle-100k (100000 lines, 17772562 bytes)

| Phase | nesso | BM25 | grep | nesso / BM25 | nesso / grep |
| --- | --- | --- | --- | --- | --- |
| Index wall time | 303.29 (300.80-305.41) s | 0.79 s | n/a | 383.91x | n/a |
| Index peak RSS | 231.20 (227.80-233.33) MiB | 76.96 (76.85-77.25) MiB | n/a | 3.00x | n/a |
| Queries total wall time | 34.34 (34.19-34.38) s | 0.65 (0.65-0.66) s | 0.77 (0.77-0.79) s | 52.83x | 44.60x |
| Query latency, median | 1.00 (1.00-1.00) s | 0.01 (0.01-0.01) s | 0.02 (0.02-0.02) s | 111.05x | 54.66x |
| Query peak RSS | 170.35 (170.33-170.54) MiB | 77.07 (77.00-77.07) MiB | 77.09 (76.99-77.10) MiB | 2.21x | 2.21x |
| Cold time to first result | 301.28 (300.40-301.41) s | 0.80 (0.79-0.80) s | 0.19 (0.19-0.20) s | 376.60x | 1585.68x |

n/a: the engine has no such phase (grep builds no index) or no value.
### Speed and memory (development only, machine-dependent)

nesso, BM25 and grep ran in this one job on this one runner, so the ratios are comparable across engines; absolute numbers are not comparable across runners or days. Nothing here gates the job.

nesso mode `auto`, NESSO_THREADS=1, 3 repeats (median, min-max in parentheses), 4 CPUs, AMD EPYC 7763 64-Core Processor.

#### thunderbird-needle-1m (1000000 lines, 129144393 bytes)

| Phase | nesso | BM25 | grep | nesso / BM25 | nesso / grep |
| --- | --- | --- | --- | --- | --- |
| Index wall time | 1716.85 (1715.44-1718.11) s | 7.34 (7.32-7.38) s | n/a | 233.90x | n/a |
| Index peak RSS | 722.65 (722.60-722.78) MiB | 338.97 (338.96-339.05) MiB | n/a | 2.13x | n/a |
| Queries total wall time | 37.38 (37.25-37.45) s | 0.87 (0.86-0.90) s | 3.31 (3.29-3.34) s | 42.97x | 11.29x |
| Query latency, median | 3.68 (3.68-3.69) s | 0.02 (0.02-0.02) s | 0.20 (0.20-0.20) s | 196.47x | 18.85x |
| Query peak RSS | 866.13 (866.06-866.29) MiB | 339.16 (339.07-339.27) MiB | 517.85 (507.36-518.14) MiB | 2.55x | 1.67x |
| Cold time to first result | 1704.03 (1699.01-1711.56) s | 7.41 (7.38-7.41) s | 0.67 (0.67-0.68) s | 229.96x | 2543.33x |

n/a: the engine has no such phase (grep builds no index) or no value.

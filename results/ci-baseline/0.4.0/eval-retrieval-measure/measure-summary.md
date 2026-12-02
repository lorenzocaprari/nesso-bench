### Speed and memory (development only, machine-dependent)

nesso, BM25 and grep ran in this one job on this one runner, so the ratios are comparable across engines; absolute numbers are not comparable across runners or days. Nothing here gates the job.

nesso mode `auto`, NESSO_THREADS=1, 3 repeats (median, min-max in parentheses), 4 CPUs, AMD EPYC 9V74 80-Core Processor.

#### bgl-needle-100k (100000 lines, 17772562 bytes)

| Phase | nesso | BM25 | grep | nesso / BM25 | nesso / grep |
| --- | --- | --- | --- | --- | --- |
| Index wall time | 2.89 (2.84-2.92) s | 0.74 (0.72-0.77) s | n/a | 3.91x | n/a |
| Index peak RSS | 129.72 (129.64-129.96) MiB | 77.06 (77.06-77.17) MiB | n/a | 1.68x | n/a |
| Queries total wall time | 12.34 (12.34-12.35) s | 0.50 s | 0.63 s | 24.68x | 19.59x |
| Query latency, median | 0.36 (0.36-0.36) s | 0.01 (0.01-0.01) s | 0.02 (0.01-0.02) s | 53.31x | 23.84x |
| Query peak RSS | 140.99 (140.91-141.14) MiB | 77.07 (77.03-77.28) MiB | 77.04 (77.00-77.04) MiB | 1.83x | 1.83x |
| Cold time to first result | 1.74 (1.72-1.74) s | 0.77 s | 0.16 s | 2.26x | 10.88x |

n/a: the engine has no such phase (grep builds no index) or no value.
### Speed and memory (development only, machine-dependent)

nesso, BM25 and grep ran in this one job on this one runner, so the ratios are comparable across engines; absolute numbers are not comparable across runners or days. Nothing here gates the job.

nesso mode `auto`, NESSO_THREADS=1, 3 repeats (median, min-max in parentheses), 4 CPUs, AMD EPYC 9V74 80-Core Processor.

#### thunderbird-needle-1m (1000000 lines, 129144393 bytes)

| Phase | nesso | BM25 | grep | nesso / BM25 | nesso / grep |
| --- | --- | --- | --- | --- | --- |
| Index wall time | 53.65 (53.62-53.66) s | 6.57 (6.46-6.62) s | n/a | 8.17x | n/a |
| Index peak RSS | 339.29 (339.00-339.34) MiB | 338.92 (338.86-339.00) MiB | n/a | 1.00x | n/a |
| Queries total wall time | 15.80 (15.76-15.91) s | 0.70 (0.68-0.71) s | 2.76 (2.74-2.77) s | 22.57x | 5.72x |
| Query latency, median | 1.54 (1.53-1.55) s | 0.01 (0.01-0.01) s | 0.17 (0.17-0.17) s | 107.53x | 9.23x |
| Query peak RSS | 566.38 (566.25-566.54) MiB | 338.96 (338.90-339.02) MiB | 517.98 (517.80-518.06) MiB | 1.67x | 1.09x |
| Cold time to first result | 48.63 (48.62-48.76) s | 6.64 (6.63-7.75) s | 0.55 (0.54-0.55) s | 7.32x | 88.42x |

n/a: the engine has no such phase (grep builds no index) or no value.

# Scorecard smoke timing report (development-only)

**Development-only. Do not publish or quote these timings as a benchmark result.** Measured on shared GitHub-hosted runners. Published results come from the fixed benchmark machine.

- Run: [50673987203](https://github.com/lorenzocaprari/nesso-bench/actions/runs/50673987203) (`schedule`) at `983f9c5e682355c1183924c92e2bf1eb0e8415f5`.
- nesso main: `0.5.0+g5489f771b0ad` from Package run [50609206922](https://github.com/lorenzocaprari/nesso/actions/runs/50609206922) at `5489f771b0ad4e4d20b5428bbca78f2c8ec97c98`.
- nesso release scored in this run: `0.3.1`.
- Previous scheduled run: [49227726696](https://github.com/lorenzocaprari/nesso-bench/actions/runs/49227726696) at `2026-12-14T08:47:36Z`.

### Quality margins (deterministic)

Quality does not depend on the runner. The margin is nesso `auto` MRR minus the best other engine's MRR in this run (`scripts/eval-retrieval-compare --margins`). Compared with the `0.3.1` release scored in this run, and with the previous scheduled run.

| suite | system | class | main margin | main rival | 0.3.1 margin | 0.3.1 rival | Δ vs 0.3.1 | previous margin | previous rival | Δ vs previous |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2k | hdfs-2k | cause | -0.285 | ck | -0.243 | ck | -0.042 | -0.285 | ck | +0.000 |
| 2k | hdfs-2k | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| 2k | hdfs-2k | paraphrase | -0.044 | xerj-neural | +0.026 | xerj-neural | -0.070 | -0.044 | xerj-neural | +0.000 |
| 2k | hdfs-2k | overall | +0.042 | bm25 | +0.080 | bm25 | -0.037 | +0.042 | bm25 | +0.000 |
| 2k | bgl-2k | cause | -0.003 | xerj-neural | +0.042 | xerj-neural | -0.045 | -0.003 | xerj-neural | +0.000 |
| 2k | bgl-2k | exact_id | -0.030 | ripgrep | +0.000 | ripgrep | -0.030 | -0.030 | ripgrep | +0.000 |
| 2k | bgl-2k | paraphrase | +0.040 | xerj-semantic | +0.000 | xerj-semantic | +0.040 | +0.040 | xerj-semantic | +0.000 |
| 2k | bgl-2k | overall | +0.089 | bm25 | +0.100 | bm25 | -0.012 | +0.089 | bm25 | +0.000 |
| 2k | thunderbird-2k | cause | -0.138 | xerj-neural | +0.035 | xerj-neural | -0.172 | -0.138 | xerj-neural | +0.000 |
| 2k | thunderbird-2k | exact_id | +0.000 | bm25 | +0.000 | bm25 | +0.000 | +0.000 | bm25 | +0.000 |
| 2k | thunderbird-2k | paraphrase | -0.033 | bm25 | +0.039 | bm25 | -0.072 | -0.033 | bm25 | +0.000 |
| 2k | thunderbird-2k | overall | +0.012 | bm25 | +0.094 | bm25 | -0.081 | +0.012 | bm25 | +0.000 |
| 2k | openssh-2k | cause | +0.081 | xerj-neural | -0.069 | xerj-neural | +0.150 | +0.045 | xerj-neural | +0.036 |
| 2k | openssh-2k | exact_id | -0.030 | xerj-semantic | +0.000 | xerj-semantic | -0.030 | -0.030 | xerj-semantic | +0.000 |
| 2k | openssh-2k | paraphrase | -0.098 | xerj-neural | -0.119 | xerj-neural | +0.022 | -0.098 | xerj-neural | +0.000 |
| 2k | openssh-2k | overall | +0.077 | bm25 | +0.030 | bm25 | +0.047 | +0.065 | bm25 | +0.012 |
| 2k | linux-2k | cause | +0.101 | xerj-neural | -0.006 | xerj-neural | +0.108 | +0.101 | xerj-neural | +0.000 |
| 2k | linux-2k | exact_id | -0.020 | ripgrep | -0.020 | ripgrep | +0.000 | -0.020 | ripgrep | +0.000 |
| 2k | linux-2k | paraphrase | -0.040 | xerj-neural | -0.032 | xerj-neural | -0.008 | -0.040 | xerj-neural | +0.000 |
| 2k | linux-2k | overall | +0.176 | bm25 | +0.143 | bm25 | +0.033 | +0.176 | bm25 | +0.000 |
| 2k | apache-2k | cause | +0.010 | vecgrep | +0.010 | vecgrep | +0.000 | +0.010 | vecgrep | +0.000 |
| 2k | apache-2k | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| 2k | apache-2k | paraphrase | -0.109 | bm25 | -0.059 | bm25 | -0.050 | -0.109 | bm25 | +0.000 |
| 2k | apache-2k | overall | +0.036 | bm25 | +0.051 | bm25 | -0.015 | +0.036 | bm25 | +0.000 |
| 2k | overall | cause | +0.006 | xerj-neural | +0.006 | xerj-neural | -0.000 | -0.000 | xerj-neural | +0.006 |
| 2k | overall | exact_id | -0.013 | bm25 | -0.003 | bm25 | -0.010 | -0.013 | bm25 | +0.000 |
| 2k | overall | paraphrase | -0.012 | xerj-neural | +0.010 | xerj-neural | -0.022 | -0.012 | xerj-neural | +0.000 |
| 2k | overall | overall | +0.073 | bm25 | +0.084 | bm25 | -0.011 | +0.071 | bm25 | +0.002 |
| formats | hadoop-2k | cause | -0.169 | opensearch-knn | -0.058 | opensearch-knn | -0.110 | -0.155 | opensearch-knn | -0.014 |
| formats | hadoop-2k | exact_id | +0.000 | xerj | -0.500 | xerj | +0.500 | +0.000 | xerj | +0.000 |
| formats | hadoop-2k | paraphrase | +0.049 | xerj-neural | -0.005 | xerj-neural | +0.053 | +0.049 | xerj-neural | +0.000 |
| formats | hadoop-2k | overall | +0.125 | bm25 | -0.022 | bm25 | +0.148 | +0.130 | bm25 | -0.005 |
| formats | openstack-2k | cause | +0.083 | xerj-neural | +0.020 | xerj-neural | +0.063 | +0.083 | xerj-neural | +0.000 |
| formats | openstack-2k | exact_id | +0.000 | ripgrep | +0.000 | ripgrep | +0.000 | +0.000 | ripgrep | +0.000 |
| formats | openstack-2k | paraphrase | +0.042 | bm25 | +0.042 | bm25 | +0.000 | +0.042 | bm25 | +0.000 |
| formats | openstack-2k | overall | +0.093 | bm25 | +0.072 | bm25 | +0.021 | +0.093 | bm25 | +0.000 |
| formats | healthapp-2k | cause | +0.044 | xerj-neural | +0.052 | xerj-neural | -0.008 | +0.044 | xerj-neural | +0.000 |
| formats | healthapp-2k | exact_id | -0.056 | xerj | +0.000 | xerj | -0.056 | -0.056 | xerj | +0.000 |
| formats | healthapp-2k | paraphrase | +0.122 | xerj-neural | +0.122 | xerj-neural | +0.000 | +0.122 | xerj-neural | +0.000 |
| formats | healthapp-2k | overall | +0.265 | bm25 | +0.286 | bm25 | -0.021 | +0.265 | bm25 | +0.000 |
| formats | overall | cause | -0.014 | opensearch-knn | +0.005 | opensearch-knn | -0.018 | -0.009 | opensearch-knn | -0.005 |
| formats | overall | exact_id | -0.019 | ripgrep | -0.167 | ripgrep | +0.148 | -0.019 | ripgrep | +0.000 |
| formats | overall | paraphrase | +0.085 | xerj-neural | +0.067 | xerj-neural | +0.018 | +0.085 | xerj-neural | +0.000 |
| formats | overall | overall | +0.161 | bm25 | +0.112 | bm25 | +0.049 | +0.162 | bm25 | -0.002 |
| json | hdfs-2k-json | cause | -0.176 | ck | -0.156 | ck | -0.020 | -0.176 | ck | +0.000 |
| json | hdfs-2k-json | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| json | hdfs-2k-json | paraphrase | -0.011 | vecgrep | +0.059 | vecgrep | -0.070 | -0.011 | vecgrep | +0.000 |
| json | hdfs-2k-json | overall | +0.060 | bm25 | +0.090 | bm25 | -0.030 | +0.060 | bm25 | +0.000 |
| json | overall | cause | -0.176 | ck | -0.156 | ck | -0.020 | -0.176 | ck | +0.000 |
| json | overall | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| json | overall | paraphrase | -0.011 | vecgrep | +0.059 | vecgrep | -0.070 | -0.011 | vecgrep | +0.000 |
| json | overall | overall | +0.060 | bm25 | +0.090 | bm25 | -0.030 | +0.060 | bm25 | +0.000 |
| bundle | support-bundle | cause | -0.125 | vecgrep | -0.092 | vecgrep | -0.034 | -0.125 | vecgrep | +0.000 |
| bundle | support-bundle | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| bundle | support-bundle | paraphrase | +0.056 | xerj-neural | +0.042 | xerj-neural | +0.014 | +0.056 | xerj-neural | +0.000 |
| bundle | support-bundle | overall | +0.035 | xerj | +0.042 | xerj | -0.007 | +0.035 | xerj | +0.000 |
| bundle | overall | cause | -0.125 | vecgrep | -0.092 | vecgrep | -0.034 | -0.125 | vecgrep | +0.000 |
| bundle | overall | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| bundle | overall | paraphrase | +0.056 | xerj-neural | +0.042 | xerj-neural | +0.014 | +0.056 | xerj-neural | +0.000 |
| bundle | overall | overall | +0.035 | xerj | +0.042 | xerj | -0.007 | +0.035 | xerj | +0.000 |
| bgl-needle-100k | bgl-needle-100k | keyword | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| bgl-needle-100k | bgl-needle-100k | symptom | +0.127 | bm25 | +0.138 | bm25 | -0.012 | +0.127 | bm25 | +0.000 |
| bgl-needle-100k | bgl-needle-100k | overall | +0.063 | bm25 | +0.069 | bm25 | -0.006 | +0.063 | bm25 | +0.000 |
| bgl-needle-100k | overall | keyword | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| bgl-needle-100k | overall | symptom | +0.127 | bm25 | +0.138 | bm25 | -0.012 | +0.127 | bm25 | +0.000 |
| bgl-needle-100k | overall | overall | +0.063 | bm25 | +0.069 | bm25 | -0.006 | +0.063 | bm25 | +0.000 |

Δ is this run's nesso main margin minus the other margin. Positive means main leads the best other engine by more (or trails it by less). A different rival means the best other engine changed.

### In-job timing ratios (development-only, one runner)

ripgrep, BM25, OpenSearch, and xerj BM25 ran in the nesso job, on the same runner as nesso main and nesso `0.3.1`. Each ratio is that engine's time divided by the reference. Above 1× the engine is slower. Query p50 uses nesso mode `auto` and is the median of the per-dataset ratios. Index ratios sum index wall time over the datasets both finished. grep is the grep measured in the nesso main run; a dataset that run did not measure uses the release run's grep, still the same job. grep and ripgrep do not build an index, so index ratios are against nesso only. An engine is not ratioed to itself.

nesso main is `0.5.0+g5489f771b0ad`. The release column is nesso `0.3.1`.

CPU: Intel(R) Xeon(R) 6975P-C.

| suite | engine | index s | index ÷ nesso main | index ÷ nesso release | query p50 s | p50 ÷ nesso main | p50 ÷ nesso release | p50 ÷ grep | p50 ÷ ripgrep |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2k | ripgrep | — | — | — | 0.005 | 0.06× | 0.02× | 1.62× | — |
| 2k | bm25 | 0.650 | 0.26× | 0.06× | 0.000 | 0.00× | 0.00× | 0.10× | 0.06× |
| 2k | opensearch | 92.6 | 36.6× | 9.02× | 0.005 | 0.07× | 0.02× | 1.78× | 1.10× |
| 2k | xerj | 3.040 | 1.20× | 0.30× | 0.001 | 0.01× | 0.00× | 0.35× | 0.21× |
| formats | ripgrep | — | — | — | 0.006 | 0.07× | 0.03× | 1.58× | — |
| formats | bm25 | 0.350 | 0.22× | 0.13× | 0.000 | 0.00× | 0.00× | 0.10× | 0.07× |
| formats | opensearch | 49.2 | 31.5× | 18.3× | 0.007 | 0.08× | 0.03× | 1.76× | 1.07× |
| formats | xerj | 1.540 | 0.99× | 0.57× | 0.001 | 0.01× | 0.00× | 0.27× | 0.17× |
| json | ripgrep | — | — | — | 0.006 | 0.07× | 0.03× | 1.54× | — |
| json | bm25 | 0.110 | 0.33× | 0.26× | 0.001 | 0.01× | 0.00× | 0.24× | 0.16× |
| json | opensearch | 16.2 | 49.1× | 37.7× | 0.004 | 0.05× | 0.02× | 1.17× | 0.76× |
| json | xerj | 0.520 | 1.58× | 1.21× | 0.001 | 0.01× | 0.00× | 0.30× | 0.20× |
| bgl-needle-100k | ripgrep | — | — | — | 0.016 | 0.06× | 0.03× | 0.99× | — |
| bgl-needle-100k | bm25 | 0.530 | 0.23× | 0.01× | 0.006 | 0.02× | 0.01× | 0.35× | 0.35× |
| bgl-needle-100k | opensearch | 18.5 | 8.03× | 0.27× | 0.005 | 0.02× | 0.01× | 0.34× | 0.34× |
| bgl-needle-100k | xerj | 3.860 | 1.68× | 0.06× | 0.001 | 0.00× | 0.00× | 0.08× | 0.08× |

### Embedding engines, one job each (development-only)

diy-faiss, OpenSearch k-NN, xerj-neural, xerj-semantic, ck, and vecgrep each ran in their own job. A timing from one job is not compared with a timing from another, nor with nesso. An engine is shown only as its own trend, and only after 4 kept runs measured that suite. Until then the seconds stay in `report.json` so a later run can complete the trend, and are not shown here.

#### diy-faiss

`2k`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 190.5 | 0.008 | AMD EPYC 9V45 96-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 127.1 | 0.009 | Intel(R) Xeon(R) 6975P-C |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 162.1 | 0.010 | INTEL(R) XEON(R) PLATINUM 8573C |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 207.2 | 0.010 | AMD EPYC 9V74 80-Core Processor |

latest ÷ median of the earlier runs of this engine on this suite: index 1.28×, query p50 1.20×. Development-only, hosted runners. Not a comparison with another engine.

`formats`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 158.3 | 0.009 | AMD EPYC 9V45 96-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 103.2 | 0.008 | Intel(R) Xeon(R) 6975P-C |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 133.6 | 0.010 | INTEL(R) XEON(R) PLATINUM 8573C |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 173.6 | 0.011 | AMD EPYC 9V74 80-Core Processor |

latest ÷ median of the earlier runs of this engine on this suite: index 1.30×, query p50 1.19×. Development-only, hosted runners. Not a comparison with another engine.

`json`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 55.7 | 0.008 | AMD EPYC 9V45 96-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 36.7 | 0.008 | Intel(R) Xeon(R) 6975P-C |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 47.0 | 0.010 | INTEL(R) XEON(R) PLATINUM 8573C |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 58.3 | 0.011 | AMD EPYC 9V74 80-Core Processor |

latest ÷ median of the earlier runs of this engine on this suite: index 1.24×, query p50 1.30×. Development-only, hosted runners. Not a comparison with another engine.

#### opensearch-knn

`2k`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 220.3 | 0.012 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 327.9 | 0.018 | AMD EPYC 9V74 80-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 292.5 | 0.016 | AMD EPYC 9V45 96-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 310.8 | 0.021 | Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 225.8 | 0.013 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 0.75×, query p50 0.77×. Development-only, hosted runners. Not a comparison with another engine.

`formats`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 147.6 | 0.012 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 236.5 | 0.018 | AMD EPYC 9V74 80-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 210.0 | 0.016 | AMD EPYC 9V45 96-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 209.8 | 0.022 | Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 151.0 | 0.013 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 0.72×, query p50 0.76×. Development-only, hosted runners. Not a comparison with another engine.

`json`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 51.0 | 0.012 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 82.6 | 0.018 | AMD EPYC 9V74 80-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 73.1 | 0.016 | AMD EPYC 9V45 96-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 72.4 | 0.023 | Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 51.7 | 0.014 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 0.71×, query p50 0.83×. Development-only, hosted runners. Not a comparison with another engine.

#### xerj-neural

`2k`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 417.4 | 0.020 | AMD EPYC 7763 64-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 402.1 | 0.018 | AMD EPYC 7763 64-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 305.1 | 0.015 | AMD EPYC 9V45 96-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 300.3 | 0.012 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 382.1 | 0.018 | AMD EPYC 9V74 80-Core Processor |

latest ÷ median of the earlier runs of this engine on this suite: index 1.08×, query p50 1.07×. Development-only, hosted runners. Not a comparison with another engine.

`formats`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 365.9 | 0.021 | AMD EPYC 7763 64-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 353.6 | 0.020 | AMD EPYC 7763 64-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 262.2 | 0.015 | AMD EPYC 9V45 96-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 258.9 | 0.013 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 324.5 | 0.019 | AMD EPYC 9V74 80-Core Processor |

latest ÷ median of the earlier runs of this engine on this suite: index 1.05×, query p50 1.07×. Development-only, hosted runners. Not a comparison with another engine.

`json`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 118.0 | 0.021 | AMD EPYC 7763 64-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 113.5 | 0.019 | AMD EPYC 7763 64-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 87.5 | 0.015 | AMD EPYC 9V45 96-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 83.2 | 0.013 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 105.8 | 0.018 | AMD EPYC 9V74 80-Core Processor |

latest ÷ median of the earlier runs of this engine on this suite: index 1.05×, query p50 1.03×. Development-only, hosted runners. Not a comparison with another engine.

#### xerj-semantic

`2k`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 3.050 | 0.002 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 3.910 | 0.002 | AMD EPYC 9V45 96-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 4.540 | 0.003 | AMD EPYC 7763 64-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 3.890 | 0.002 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 4.150 | 0.002 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 1.06×, query p50 1.01×. Development-only, hosted runners. Not a comparison with another engine.

`formats`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 1.500 | 0.002 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 1.780 | 0.002 | AMD EPYC 9V45 96-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 2.490 | 0.003 | AMD EPYC 7763 64-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 2.110 | 0.002 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 2.150 | 0.002 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 1.11×, query p50 0.99×. Development-only, hosted runners. Not a comparison with another engine.

`json`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 0.520 | 0.002 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 0.590 | 0.002 | AMD EPYC 9V45 96-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 0.780 | 0.003 | AMD EPYC 7763 64-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 0.720 | 0.002 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 0.730 | 0.002 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 1.11×, query p50 1.01×. Development-only, hosted runners. Not a comparison with another engine.

`bgl-needle-100k`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 19.4 | 0.003 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 16.9 | 0.003 | AMD EPYC 9V45 96-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 23.4 | 0.003 | AMD EPYC 7763 64-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 19.6 | 0.003 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 20.1 | 0.004 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 1.03×, query p50 1.14×. Development-only, hosted runners. Not a comparison with another engine.

#### ck

`2k`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 186.8 | 0.457 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 258.6 | 0.477 | AMD EPYC 9V74 80-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 296.9 | 0.611 | AMD EPYC 7763 64-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 187.1 | 0.456 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 192.7 | 0.433 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 0.86×, query p50 0.93×. Development-only, hosted runners. Not a comparison with another engine.

`json`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 52.0 | 0.443 | Intel(R) Xeon(R) 6975P-C |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 72.2 | 0.475 | AMD EPYC 9V74 80-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 82.8 | 0.612 | AMD EPYC 7763 64-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 52.0 | 0.459 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 53.2 | 0.438 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 0.86×, query p50 0.94×. Development-only, hosted runners. Not a comparison with another engine.

#### vecgrep

`2k`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 64.6 | 0.262 | AMD EPYC 7763 64-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 64.9 | 0.261 | AMD EPYC 7763 64-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 56.1 | 0.215 | AMD EPYC 9V74 80-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 38.4 | 0.184 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 36.7 | 0.175 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 0.61×, query p50 0.74×. Development-only, hosted runners. Not a comparison with another engine.

`formats`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 45.1 | 0.261 | AMD EPYC 7763 64-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 45.5 | 0.263 | AMD EPYC 7763 64-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 39.0 | 0.215 | AMD EPYC 9V74 80-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 27.0 | 0.186 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 25.6 | 0.171 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 0.61×, query p50 0.72×. Development-only, hosted runners. Not a comparison with another engine.

`json`, this engine only. Not a comparison with another engine.

| run | recorded | event | index wall s | query p50 s | CPU |
| --- | --- | --- | --- | --- | --- |
| 45286163519 | 2026-11-24T00:32:09Z | workflow_dispatch | 21.0 | 0.263 | AMD EPYC 7763 64-Core Processor |
| 46319381153 | 2026-11-30T00:00:59Z | schedule | 21.2 | 0.263 | AMD EPYC 7763 64-Core Processor |
| 47712390361 | 2026-12-06T23:47:04Z | schedule | 18.2 | 0.220 | AMD EPYC 9V74 80-Core Processor |
| 49227726696 | 2026-12-14T08:47:36Z | schedule | 12.5 | 0.186 | Intel(R) Xeon(R) 6975P-C |
| 50673987203 | 2026-12-20T21:22:27Z | schedule | 12.0 | 0.171 | Intel(R) Xeon(R) 6975P-C |

latest ÷ median of the earlier runs of this engine on this suite: index 0.61×, query p50 0.71×. Development-only, hosted runners. Not a comparison with another engine.

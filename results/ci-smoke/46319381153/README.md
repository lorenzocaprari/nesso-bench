# Scorecard smoke timing report (development-only)

**Development-only. Do not publish or quote these timings as a benchmark result.** Measured on shared GitHub-hosted runners. Published results come from the fixed benchmark machine.

- Run: [46319381153](https://github.com/lorenzocaprari/nesso-bench/actions/runs/46319381153) (`schedule`) at `dc2f9b341cc00e8954e963957bfd20ff43710e80`.
- nesso main: `0.3.1+g951c4016633b` from Package run [46263112388](https://github.com/lorenzocaprari/nesso/actions/runs/46263112388) at `951c4016633b96eeb86e1fd200d3a457ec20c043`.
- nesso release scored in this run: `0.3.1`.
- Previous scheduled run: none is committed yet.

### Quality margins (deterministic)

Quality does not depend on the runner. The margin is nesso `auto` MRR minus the best other engine's MRR in this run (`scripts/eval-retrieval-compare --margins`). Compared with the `0.3.1` release scored in this run, and with the previous scheduled run.

| suite | system | class | main margin | main rival | 0.3.1 margin | 0.3.1 rival | Δ vs 0.3.1 | previous margin | previous rival | Δ vs previous |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2k | hdfs-2k | cause | -0.285 | ck | -0.243 | ck | -0.042 | — | — | — |
| 2k | hdfs-2k | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | — | — | — |
| 2k | hdfs-2k | paraphrase | -0.044 | xerj-neural | +0.026 | xerj-neural | -0.070 | — | — | — |
| 2k | hdfs-2k | overall | +0.042 | bm25 | +0.080 | bm25 | -0.037 | — | — | — |
| 2k | bgl-2k | cause | -0.003 | xerj-neural | +0.042 | xerj-neural | -0.045 | — | — | — |
| 2k | bgl-2k | exact_id | -0.030 | ripgrep | +0.000 | ripgrep | -0.030 | — | — | — |
| 2k | bgl-2k | paraphrase | +0.040 | xerj-semantic | +0.000 | xerj-semantic | +0.040 | — | — | — |
| 2k | bgl-2k | overall | +0.089 | bm25 | +0.100 | bm25 | -0.012 | — | — | — |
| 2k | thunderbird-2k | cause | -0.138 | xerj-neural | +0.035 | xerj-neural | -0.172 | — | — | — |
| 2k | thunderbird-2k | exact_id | +0.000 | bm25 | +0.000 | bm25 | +0.000 | — | — | — |
| 2k | thunderbird-2k | paraphrase | -0.033 | bm25 | +0.039 | bm25 | -0.072 | — | — | — |
| 2k | thunderbird-2k | overall | +0.012 | bm25 | +0.094 | bm25 | -0.081 | — | — | — |
| 2k | openssh-2k | cause | +0.081 | xerj-neural | -0.069 | xerj-neural | +0.150 | — | — | — |
| 2k | openssh-2k | exact_id | -0.030 | xerj-semantic | +0.000 | xerj-semantic | -0.030 | — | — | — |
| 2k | openssh-2k | paraphrase | -0.098 | xerj-neural | -0.119 | xerj-neural | +0.022 | — | — | — |
| 2k | openssh-2k | overall | +0.077 | bm25 | +0.030 | bm25 | +0.047 | — | — | — |
| 2k | linux-2k | cause | +0.101 | xerj-neural | -0.006 | xerj-neural | +0.108 | — | — | — |
| 2k | linux-2k | exact_id | -0.020 | ripgrep | -0.020 | ripgrep | +0.000 | — | — | — |
| 2k | linux-2k | paraphrase | -0.040 | xerj-neural | -0.032 | xerj-neural | -0.008 | — | — | — |
| 2k | linux-2k | overall | +0.176 | bm25 | +0.143 | bm25 | +0.033 | — | — | — |
| 2k | apache-2k | cause | +0.010 | vecgrep | +0.010 | vecgrep | +0.000 | — | — | — |
| 2k | apache-2k | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | — | — | — |
| 2k | apache-2k | paraphrase | -0.109 | bm25 | -0.059 | bm25 | -0.050 | — | — | — |
| 2k | apache-2k | overall | +0.036 | bm25 | +0.051 | bm25 | -0.015 | — | — | — |
| 2k | overall | cause | +0.006 | xerj-neural | +0.006 | xerj-neural | -0.000 | — | — | — |
| 2k | overall | exact_id | -0.013 | bm25 | -0.003 | bm25 | -0.010 | — | — | — |
| 2k | overall | paraphrase | -0.012 | xerj-neural | +0.010 | xerj-neural | -0.022 | — | — | — |
| 2k | overall | overall | +0.073 | bm25 | +0.084 | bm25 | -0.011 | — | — | — |
| formats | hadoop-2k | cause | -0.169 | diy-faiss | -0.058 | diy-faiss | -0.110 | — | — | — |
| formats | hadoop-2k | exact_id | +0.000 | xerj | -0.500 | xerj | +0.500 | — | — | — |
| formats | hadoop-2k | paraphrase | +0.049 | xerj-neural | -0.005 | xerj-neural | +0.053 | — | — | — |
| formats | hadoop-2k | overall | +0.125 | bm25 | -0.022 | bm25 | +0.148 | — | — | — |
| formats | openstack-2k | cause | +0.083 | xerj-neural | +0.020 | xerj-neural | +0.063 | — | — | — |
| formats | openstack-2k | exact_id | +0.000 | ripgrep | +0.000 | ripgrep | +0.000 | — | — | — |
| formats | openstack-2k | paraphrase | +0.042 | bm25 | +0.042 | bm25 | +0.000 | — | — | — |
| formats | openstack-2k | overall | +0.093 | bm25 | +0.072 | bm25 | +0.021 | — | — | — |
| formats | healthapp-2k | cause | +0.044 | xerj-neural | +0.052 | xerj-neural | -0.008 | — | — | — |
| formats | healthapp-2k | exact_id | -0.056 | xerj | +0.000 | xerj | -0.056 | — | — | — |
| formats | healthapp-2k | paraphrase | +0.122 | xerj-neural | +0.122 | xerj-neural | +0.000 | — | — | — |
| formats | healthapp-2k | overall | +0.265 | bm25 | +0.286 | bm25 | -0.021 | — | — | — |
| formats | overall | cause | -0.014 | diy-faiss | +0.005 | diy-faiss | -0.018 | — | — | — |
| formats | overall | exact_id | -0.019 | ripgrep | -0.167 | ripgrep | +0.148 | — | — | — |
| formats | overall | paraphrase | +0.085 | xerj-neural | +0.067 | xerj-neural | +0.018 | — | — | — |
| formats | overall | overall | +0.161 | bm25 | +0.112 | bm25 | +0.049 | — | — | — |
| json | hdfs-2k-json | cause | -0.176 | ck | -0.156 | ck | -0.020 | — | — | — |
| json | hdfs-2k-json | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | — | — | — |
| json | hdfs-2k-json | paraphrase | -0.051 | vecgrep | +0.059 | vecgrep | -0.110 | — | — | — |
| json | hdfs-2k-json | overall | +0.046 | bm25 | +0.090 | bm25 | -0.043 | — | — | — |
| json | overall | cause | -0.176 | ck | -0.156 | ck | -0.020 | — | — | — |
| json | overall | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | — | — | — |
| json | overall | paraphrase | -0.051 | vecgrep | +0.059 | vecgrep | -0.110 | — | — | — |
| json | overall | overall | +0.046 | bm25 | +0.090 | bm25 | -0.043 | — | — | — |
| bundle | support-bundle | cause | -0.125 | vecgrep | -0.092 | vecgrep | -0.034 | — | — | — |
| bundle | support-bundle | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | — | — | — |
| bundle | support-bundle | paraphrase | +0.056 | xerj-neural | +0.042 | xerj-neural | +0.014 | — | — | — |
| bundle | support-bundle | overall | +0.035 | xerj | +0.042 | xerj | -0.007 | — | — | — |
| bundle | overall | cause | -0.125 | vecgrep | -0.092 | vecgrep | -0.034 | — | — | — |
| bundle | overall | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | — | — | — |
| bundle | overall | paraphrase | +0.056 | xerj-neural | +0.042 | xerj-neural | +0.014 | — | — | — |
| bundle | overall | overall | +0.035 | xerj | +0.042 | xerj | -0.007 | — | — | — |
| bgl-needle-100k | bgl-needle-100k | keyword | +0.000 | xerj | +0.000 | xerj | +0.000 | — | — | — |
| bgl-needle-100k | bgl-needle-100k | symptom | +0.127 | bm25 | +0.138 | bm25 | -0.012 | — | — | — |
| bgl-needle-100k | bgl-needle-100k | overall | +0.063 | bm25 | +0.069 | bm25 | -0.006 | — | — | — |
| bgl-needle-100k | overall | keyword | +0.000 | xerj | +0.000 | xerj | +0.000 | — | — | — |
| bgl-needle-100k | overall | symptom | +0.127 | bm25 | +0.138 | bm25 | -0.012 | — | — | — |
| bgl-needle-100k | overall | overall | +0.063 | bm25 | +0.069 | bm25 | -0.006 | — | — | — |

Δ is this run's nesso main margin minus the other margin. Positive means main leads the best other engine by more (or trails it by less). A different rival means the best other engine changed.

### In-job timing ratios (development-only, one runner)

ripgrep, BM25, OpenSearch, and xerj BM25 ran in the nesso job, on the same runner as nesso main and nesso `0.3.1`. Each ratio is that engine's time divided by the reference. Above 1× the engine is slower. Query p50 uses nesso mode `auto` and is the median of the per-dataset ratios. Index ratios sum index wall time over the datasets both finished. grep is the grep measured in the nesso main run; a dataset that run did not measure uses the release run's grep, still the same job. grep and ripgrep do not build an index, so index ratios are against nesso only. An engine is not ratioed to itself.

nesso main is `0.3.1+g951c4016633b`. The release column is nesso `0.3.1`.

CPU: AMD EPYC 9V45 96-Core Processor.

| suite | engine | index s | index ÷ nesso main | index ÷ nesso release | query p50 s | p50 ÷ nesso main | p50 ÷ nesso release | p50 ÷ grep | p50 ÷ ripgrep |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2k | ripgrep | — | — | — | 0.005 | 0.03× | 0.02× | 1.56× | — |
| 2k | bm25 | 0.660 | 0.27× | 0.08× | 0.000 | 0.00× | 0.00× | 0.10× | 0.07× |
| 2k | opensearch | 89.2 | 36.1× | 10.4× | 0.005 | 0.03× | 0.02× | 1.54× | 1.01× |
| 2k | xerj | 2.300 | 0.93× | 0.27× | 0.001 | 0.00× | 0.00× | 0.28× | 0.17× |
| formats | ripgrep | — | — | — | 0.006 | 0.03× | 0.03× | 1.39× | — |
| formats | bm25 | 0.280 | 0.20× | 0.13× | 0.000 | 0.00× | 0.00× | 0.11× | 0.08× |
| formats | opensearch | 42.9 | 30.7× | 20.2× | 0.005 | 0.03× | 0.03× | 1.37× | 1.10× |
| formats | xerj | 1.150 | 0.82× | 0.54× | 0.001 | 0.00× | 0.00× | 0.24× | 0.17× |
| json | ripgrep | — | — | — | 0.006 | 0.03× | 0.03× | 1.49× | — |
| json | bm25 | 0.090 | 0.28× | 0.25× | 0.001 | 0.00× | 0.00× | 0.24× | 0.16× |
| json | opensearch | 13.8 | 43.1× | 38.3× | 0.004 | 0.02× | 0.02× | 1.04× | 0.70× |
| json | xerj | 0.370 | 1.16× | 1.03× | 0.001 | 0.00× | 0.00× | 0.23× | 0.16× |
| bgl-needle-100k | ripgrep | — | — | — | 0.013 | 0.04× | 0.03× | 0.94× | — |
| bgl-needle-100k | bm25 | 0.600 | 0.30× | 0.01× | 0.005 | 0.02× | 0.01× | 0.38× | 0.40× |
| bgl-needle-100k | opensearch | 15.8 | 7.87× | 0.33× | 0.006 | 0.02× | 0.01× | 0.46× | 0.49× |
| bgl-needle-100k | xerj | 3.260 | 1.62× | 0.07× | 0.001 | 0.00× | 0.00× | 0.08× | 0.08× |

### Embedding engines, one job each (development-only)

diy-faiss, OpenSearch k-NN, xerj-neural, xerj-semantic, ck, and vecgrep each ran in their own job. A timing from one job is not compared with a timing from another, nor with nesso. An engine is shown only as its own trend, and only after 4 kept runs measured that suite. Until then the seconds stay in `report.json` so a later run can complete the trend, and are not shown here.

#### diy-faiss

`diy-faiss` `2k`: 2 of 4 runs kept. No timing shown.

`diy-faiss` `formats`: 2 of 4 runs kept. No timing shown.

`diy-faiss` `json`: 2 of 4 runs kept. No timing shown.

#### opensearch-knn

`opensearch-knn` `2k`: 2 of 4 runs kept. No timing shown.

`opensearch-knn` `formats`: 2 of 4 runs kept. No timing shown.

`opensearch-knn` `json`: 2 of 4 runs kept. No timing shown.

#### xerj-neural

`xerj-neural` `2k`: 2 of 4 runs kept. No timing shown.

`xerj-neural` `formats`: 2 of 4 runs kept. No timing shown.

`xerj-neural` `json`: 2 of 4 runs kept. No timing shown.

#### xerj-semantic

`xerj-semantic` `2k`: 2 of 4 runs kept. No timing shown.

`xerj-semantic` `formats`: 2 of 4 runs kept. No timing shown.

`xerj-semantic` `json`: 2 of 4 runs kept. No timing shown.

`xerj-semantic` `bgl-needle-100k`: 2 of 4 runs kept. No timing shown.

#### ck

`ck` `2k`: 2 of 4 runs kept. No timing shown.

`ck` `json`: 2 of 4 runs kept. No timing shown.

#### vecgrep

`vecgrep` `2k`: 2 of 4 runs kept. No timing shown.

`vecgrep` `formats`: 2 of 4 runs kept. No timing shown.

`vecgrep` `json`: 2 of 4 runs kept. No timing shown.

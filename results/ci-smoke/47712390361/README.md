# Scorecard smoke timing report (development-only)

**Development-only. Do not publish or quote these timings as a benchmark result.** Measured on shared GitHub-hosted runners. Published results come from the fixed benchmark machine.

- Run: [47712390361](https://github.com/lorenzocaprari/nesso-bench/actions/runs/47712390361) (`schedule`) at `db029b3ccaf2884e0f8cd06b006a9260495f18cb`.
- nesso main: `0.4.0+g1004da0718b0` from Package run [47650354315](https://github.com/lorenzocaprari/nesso/actions/runs/47650354315) at `1004da0718b0e5f35885855d8904aabef33887b2`.
- nesso release scored in this run: `0.3.1`.
- Previous scheduled run: [46319381153](https://github.com/lorenzocaprari/nesso-bench/actions/runs/46319381153) at `2026-11-30T00:00:59Z`.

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
| 2k | openssh-2k | cause | +0.081 | xerj-neural | -0.069 | xerj-neural | +0.150 | +0.081 | xerj-neural | +0.000 |
| 2k | openssh-2k | exact_id | -0.030 | xerj-semantic | +0.000 | xerj-semantic | -0.030 | -0.030 | xerj-semantic | +0.000 |
| 2k | openssh-2k | paraphrase | -0.098 | xerj-neural | -0.119 | xerj-neural | +0.022 | -0.098 | xerj-neural | +0.000 |
| 2k | openssh-2k | overall | +0.077 | bm25 | +0.030 | bm25 | +0.047 | +0.077 | bm25 | +0.000 |
| 2k | linux-2k | cause | +0.101 | xerj-neural | -0.006 | xerj-neural | +0.108 | +0.101 | xerj-neural | +0.000 |
| 2k | linux-2k | exact_id | -0.020 | ripgrep | -0.020 | ripgrep | +0.000 | -0.020 | ripgrep | +0.000 |
| 2k | linux-2k | paraphrase | -0.040 | xerj-neural | -0.032 | xerj-neural | -0.008 | -0.040 | xerj-neural | +0.000 |
| 2k | linux-2k | overall | +0.176 | bm25 | +0.143 | bm25 | +0.033 | +0.176 | bm25 | +0.000 |
| 2k | apache-2k | cause | +0.010 | vecgrep | +0.010 | vecgrep | +0.000 | +0.010 | vecgrep | +0.000 |
| 2k | apache-2k | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| 2k | apache-2k | paraphrase | -0.109 | bm25 | -0.059 | bm25 | -0.050 | -0.109 | bm25 | +0.000 |
| 2k | apache-2k | overall | +0.036 | bm25 | +0.051 | bm25 | -0.015 | +0.036 | bm25 | +0.000 |
| 2k | overall | cause | +0.006 | xerj-neural | +0.006 | xerj-neural | -0.000 | +0.006 | xerj-neural | +0.000 |
| 2k | overall | exact_id | -0.013 | bm25 | -0.003 | bm25 | -0.010 | -0.013 | bm25 | +0.000 |
| 2k | overall | paraphrase | -0.012 | xerj-neural | +0.010 | xerj-neural | -0.022 | -0.012 | xerj-neural | +0.000 |
| 2k | overall | overall | +0.073 | bm25 | +0.084 | bm25 | -0.011 | +0.073 | bm25 | +0.000 |
| formats | hadoop-2k | cause | -0.169 | diy-faiss | -0.058 | diy-faiss | -0.110 | -0.169 | diy-faiss | +0.000 |
| formats | hadoop-2k | exact_id | +0.000 | xerj | -0.500 | xerj | +0.500 | +0.000 | xerj | +0.000 |
| formats | hadoop-2k | paraphrase | +0.049 | xerj-neural | -0.005 | xerj-neural | +0.053 | +0.049 | xerj-neural | +0.000 |
| formats | hadoop-2k | overall | +0.125 | bm25 | -0.022 | bm25 | +0.148 | +0.125 | bm25 | +0.000 |
| formats | openstack-2k | cause | +0.083 | xerj-neural | +0.020 | xerj-neural | +0.063 | +0.083 | xerj-neural | +0.000 |
| formats | openstack-2k | exact_id | +0.000 | ripgrep | +0.000 | ripgrep | +0.000 | +0.000 | ripgrep | +0.000 |
| formats | openstack-2k | paraphrase | +0.042 | bm25 | +0.042 | bm25 | +0.000 | +0.042 | bm25 | +0.000 |
| formats | openstack-2k | overall | +0.093 | bm25 | +0.072 | bm25 | +0.021 | +0.093 | bm25 | +0.000 |
| formats | healthapp-2k | cause | +0.044 | xerj-neural | +0.052 | xerj-neural | -0.008 | +0.044 | xerj-neural | +0.000 |
| formats | healthapp-2k | exact_id | -0.056 | xerj | +0.000 | xerj | -0.056 | -0.056 | xerj | +0.000 |
| formats | healthapp-2k | paraphrase | +0.122 | xerj-neural | +0.122 | xerj-neural | +0.000 | +0.122 | xerj-neural | +0.000 |
| formats | healthapp-2k | overall | +0.265 | bm25 | +0.286 | bm25 | -0.021 | +0.265 | bm25 | +0.000 |
| formats | overall | cause | -0.014 | diy-faiss | +0.005 | diy-faiss | -0.018 | -0.014 | diy-faiss | +0.000 |
| formats | overall | exact_id | -0.019 | ripgrep | -0.167 | ripgrep | +0.148 | -0.019 | ripgrep | +0.000 |
| formats | overall | paraphrase | +0.085 | xerj-neural | +0.067 | xerj-neural | +0.018 | +0.085 | xerj-neural | +0.000 |
| formats | overall | overall | +0.161 | bm25 | +0.112 | bm25 | +0.049 | +0.161 | bm25 | +0.000 |
| json | hdfs-2k-json | cause | -0.176 | ck | -0.156 | ck | -0.020 | -0.176 | ck | +0.000 |
| json | hdfs-2k-json | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| json | hdfs-2k-json | paraphrase | -0.011 | vecgrep | +0.059 | vecgrep | -0.070 | -0.051 | vecgrep | +0.040 |
| json | hdfs-2k-json | overall | +0.060 | bm25 | +0.090 | bm25 | -0.030 | +0.046 | bm25 | +0.013 |
| json | overall | cause | -0.176 | ck | -0.156 | ck | -0.020 | -0.176 | ck | +0.000 |
| json | overall | exact_id | +0.000 | xerj | +0.000 | xerj | +0.000 | +0.000 | xerj | +0.000 |
| json | overall | paraphrase | -0.011 | vecgrep | +0.059 | vecgrep | -0.070 | -0.051 | vecgrep | +0.040 |
| json | overall | overall | +0.060 | bm25 | +0.090 | bm25 | -0.030 | +0.046 | bm25 | +0.013 |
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

nesso main is `0.4.0+g1004da0718b0`. The release column is nesso `0.3.1`.

CPU: Intel(R) Xeon(R) 6975P-C.

| suite | engine | index s | index ÷ nesso main | index ÷ nesso release | query p50 s | p50 ÷ nesso main | p50 ÷ nesso release | p50 ÷ grep | p50 ÷ ripgrep |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2k | ripgrep | — | — | — | 0.005 | 0.06× | 0.02× | 1.63× | — |
| 2k | bm25 | 0.660 | 0.26× | 0.06× | 0.000 | 0.00× | 0.00× | 0.10× | 0.06× |
| 2k | opensearch | 93.1 | 36.9× | 9.10× | 0.005 | 0.06× | 0.02× | 1.73× | 1.05× |
| 2k | xerj | 1.820 | 0.72× | 0.18× | 0.001 | 0.01× | 0.00× | 0.35× | 0.20× |
| formats | ripgrep | — | — | — | 0.006 | 0.07× | 0.03× | 1.59× | — |
| formats | bm25 | 0.330 | 0.21× | 0.12× | 0.000 | 0.00× | 0.00× | 0.11× | 0.07× |
| formats | opensearch | 47.2 | 29.9× | 17.4× | 0.005 | 0.06× | 0.02× | 1.43× | 0.90× |
| formats | xerj | 0.940 | 0.59× | 0.35× | 0.001 | 0.01× | 0.00× | 0.27× | 0.17× |
| json | ripgrep | — | — | — | 0.006 | 0.07× | 0.03× | 1.60× | — |
| json | bm25 | 0.110 | 0.33× | 0.26× | 0.001 | 0.01× | 0.00× | 0.27× | 0.17× |
| json | opensearch | 15.6 | 47.2× | 36.2× | 0.005 | 0.06× | 0.02× | 1.36× | 0.85× |
| json | xerj | 0.320 | 0.97× | 0.74× | 0.001 | 0.01× | 0.00× | 0.31× | 0.19× |
| bgl-needle-100k | ripgrep | — | — | — | 0.016 | 0.06× | 0.03× | 0.99× | — |
| bgl-needle-100k | bm25 | 0.540 | 0.23× | 0.01× | 0.006 | 0.02× | 0.01× | 0.35× | 0.35× |
| bgl-needle-100k | opensearch | 18.9 | 8.03× | 0.27× | 0.006 | 0.02× | 0.01× | 0.39× | 0.39× |
| bgl-needle-100k | xerj | 3.730 | 1.59× | 0.05× | 0.001 | 0.00× | 0.00× | 0.08× | 0.08× |

### Embedding engines, one job each (development-only)

diy-faiss, OpenSearch k-NN, xerj-neural, xerj-semantic, ck, and vecgrep each ran in their own job. A timing from one job is not compared with a timing from another, nor with nesso. An engine is shown only as its own trend, and only after 4 kept runs measured that suite. Until then the seconds stay in `report.json` so a later run can complete the trend, and are not shown here.

#### diy-faiss

`diy-faiss` `2k`: 3 of 4 runs kept. No timing shown.

`diy-faiss` `formats`: 3 of 4 runs kept. No timing shown.

`diy-faiss` `json`: 3 of 4 runs kept. No timing shown.

#### opensearch-knn

`opensearch-knn` `2k`: 3 of 4 runs kept. No timing shown.

`opensearch-knn` `formats`: 3 of 4 runs kept. No timing shown.

`opensearch-knn` `json`: 3 of 4 runs kept. No timing shown.

#### xerj-neural

`xerj-neural` `2k`: 3 of 4 runs kept. No timing shown.

`xerj-neural` `formats`: 3 of 4 runs kept. No timing shown.

`xerj-neural` `json`: 3 of 4 runs kept. No timing shown.

#### xerj-semantic

`xerj-semantic` `2k`: 3 of 4 runs kept. No timing shown.

`xerj-semantic` `formats`: 3 of 4 runs kept. No timing shown.

`xerj-semantic` `json`: 3 of 4 runs kept. No timing shown.

`xerj-semantic` `bgl-needle-100k`: 3 of 4 runs kept. No timing shown.

#### ck

`ck` `2k`: 3 of 4 runs kept. No timing shown.

`ck` `json`: 3 of 4 runs kept. No timing shown.

#### vecgrep

`vecgrep` `2k`: 3 of 4 runs kept. No timing shown.

`vecgrep` `formats`: 3 of 4 runs kept. No timing shown.

`vecgrep` `json`: 3 of 4 runs kept. No timing shown.

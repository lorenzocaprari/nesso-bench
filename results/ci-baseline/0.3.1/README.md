# nesso 0.3.1 CI baselines (development-only)

**Development-only. Do not publish or quote as a benchmark result.** These reports come from
shared GitHub-hosted runners, which are too noisy to publish timings
([results policy](../../../README.md#results-policy)). Published results come only from the
fixed benchmark machine ([CONTRIBUTING.md](../../../CONTRIBUTING.md)).

This folder keeps the raw reports of the nesso 0.3.1 baseline from every CI tier: nesso's
nightly real-log bench, nesso's nightly eval retrieval and measure job, and the `nesso-baseline`
group of this repository's weekly Scorecard smoke. GitHub Actions artifacts expire, so the files
are copied here.

## nesso under test

The released nesso 0.3.1 (tag `v0.3.1` at `1a3e12284124bd1877f19c9acdbded69de2c8e17`), with the
shipped int8 model (`model.onnx` sha256 `afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1`).
Every run fetched the release binary (`NESSO_VERSION=0.3.1`). None of them scored a build of
its workflow branch.

## Sources

| folder | workflow | run | event | branch @ workflow SHA | time (UTC) | runner | artifact (expires, UTC) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `real-log-bench/` | nesso Real-log bench | [45364127002](https://github.com/lorenzocaprari/nesso/actions/runs/45364127002) | `workflow_dispatch` | `ci/real-log-hang-guard-40m` @ `c2861078c8c1b28f170dbbca950abefe082c50c3` | 24 Nov 2026 09:19–13:44 | Intel(R) Xeon(R) 6975P-C, 4 CPUs | `real-log-bench` (22 Feb 2027 09:19) |
| `eval-retrieval/` | nesso Eval retrieval | [45420446012](https://github.com/lorenzocaprari/nesso/actions/runs/45420446012) | `workflow_dispatch` | `ci/eval-timeout-240` @ `ca059330237898925390d6a82f1b224fc47fa6c2` | 24 Nov 2026 15:00–19:00 | not recorded (quality only) | `eval-retrieval` (1 Dec 2026 19:00) |
| `eval-retrieval-measure/` | nesso Eval retrieval | [45420446012](https://github.com/lorenzocaprari/nesso/actions/runs/45420446012) | `workflow_dispatch` | `ci/eval-timeout-240` @ `ca059330237898925390d6a82f1b224fc47fa6c2` | 24 Nov 2026 15:00–19:00 | AMD EPYC 7763 64-Core Processor, 4 CPUs | `eval-retrieval-measure` (1 Dec 2026 19:00) |
| `scorecard-smoke-nesso-baseline/` | nesso-bench [Scorecard smoke](../../../.github/workflows/scorecard-smoke.yml) | [46319381153](https://github.com/lorenzocaprari/nesso-bench/actions/runs/46319381153) | `schedule` | `main` @ `dc2f9b341cc00e8954e963957bfd20ff43710e80` | 29 Nov 2026 22:43 – 30 Nov 2026 00:01 | AMD EPYC 9V45 96-Core Processor, 4 CPUs, 16 GiB | `scorecard-smoke-nesso-baseline` (13 Dec 2026 23:27) |

- The eval measure files ran nesso mode `auto` with `NESSO_THREADS=1` and 3 repeats, next to
  BM25 and grep in the same job (`measure-summary.md`).
- The scorecard ran `scripts/scorecard --nesso-version 0.3.1 --dev --repeat 1 --memory-max 12G`
  with nesso and the keyword engines ripgrep, BM25, OpenSearch, and xerj on `2k`, `formats`,
  `json`, `bundle`, and `bgl-needle-100k`, all in one job (`machine.json`: `nessoSource`
  `release`, binary sha256 `a2fc15f9a609355139ef3b746e8cb15d30a3eb4f0f8509cb669f077a30dcdad5`).
  All 25 runs finished `ok` (`status.json`).

## Caveats

- **`real-log.json` records `sha` `c2861078…`.** That is the nesso workflow checkout, not the
  release tag. The job log shows `NESSO_VERSION=0.3.1` and
  `fetch-released-nesso: 0.3.1 build/nesso-release/usr/bin/nesso`, and the report's `binary` is
  that path, so the binary measured is the 0.3.1 release.
- `eval-retrieval/all_2k.json` and `formats.json` have no version field. They come from the same
  job as `needle.json` and `needle_thunderbird.json`, which record `nesso.version` `0.3.1`.
- **The three runs used three different runner CPUs.** Timings are not comparable across
  folders, runners, or days. Only ratios inside one job mean anything: nesso against BM25 and
  grep in `eval-retrieval-measure/`, and nesso against grep, ripgrep, BM25, OpenSearch, and xerj
  in `scorecard-smoke-nesso-baseline/`.
- The scorecard used `--repeat 1`: every figure there is one sample, with no spread.
- `scorecard-smoke-nesso-baseline/merged/` is left out. Each `merged/<suite>.json` merges the five
  `raw/<suite>/*.json` reports and can be rebuilt from them with `scripts/eval-retrieval-merge`.
  `status.json` still lists the `merged/` paths.
- The JSON files and `measure-summary.md` are byte-identical to the artifacts. The `.log` files
  lost the trailing spaces of their text tables to the repository's whitespace hook.
- The weekly trend summary of run 46319381153 (`README.md` and `report.json`) is on the
  [`results/ci-smoke`](https://github.com/lorenzocaprari/nesso-bench/tree/results/ci-smoke/results/ci-smoke/46319381153)
  branch. This folder keeps the raw `nesso-baseline` reports behind it. It sits outside
  `results/ci-smoke/`, so the weekly trend does not read it as history.

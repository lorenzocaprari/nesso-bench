# nesso 0.4.0 CI baselines (development-only)

**Development-only. Do not publish or quote as a benchmark result.** These reports come from
shared GitHub-hosted runners, which are too noisy to publish timings
([results policy](../../../README.md#results-policy)). Published results come only from the
fixed benchmark machine ([CONTRIBUTING.md](../../../CONTRIBUTING.md)).

This folder keeps the raw reports of the nesso 0.4.0 baseline from the scheduled real-log bench
and eval retrieval jobs that ran on the v0.4.0 tag commit. GitHub Actions artifacts expire, so
the files are copied here. No Scorecard smoke run has scored nesso 0.4.0 yet, so there is no
`scorecard-smoke-*/` folder.

## nesso under test

The nesso sources at tag `v0.4.0` (`e9b9157389ef0f07fd4e84f8e8a6e11f4a0beb65`). Both jobs ran
with `NESSO_VERSION` unset, so they built the workflow checkout (`NESSO_BINARY=build/Release/src/nesso`,
`NESSO_MODEL_DIR=models`) rather than fetching a GitHub Release asset. The eval reports record
`nesso.version` `0.4.0+ge9b9157389ef` and the int8 model (`model.onnx` sha256
`afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1`). The v0.4.0 GitHub Release
was published after these runs (Release workflow
[46827157026](https://github.com/lorenzocaprari/nesso/actions/runs/46827157026) started 2 Dec
2026 06:45 UTC).

## Sources

| folder | workflow | run | event | branch @ workflow SHA | time (UTC) | runner | artifact (expires, UTC) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `real-log-bench/` | nesso Real-log bench | [46778661886](https://github.com/lorenzocaprari/nesso/actions/runs/46778661886) | `schedule` | `main` @ `e9b9157389ef0f07fd4e84f8e8a6e11f4a0beb65` | 2 Dec 2026 00:24–00:33 | AMD EPYC 7763 64-Core Processor, 4 CPUs | `real-log-bench` (2 Mar 2027 00:24) |
| `eval-retrieval/` | nesso Eval retrieval | [46804363838](https://github.com/lorenzocaprari/nesso/actions/runs/46804363838) | `schedule` | `main` @ `e9b9157389ef0f07fd4e84f8e8a6e11f4a0beb65` | 2 Dec 2026 03:41–03:52 | not recorded (quality only) | `eval-retrieval` (9 Dec 2026 03:52) |
| `eval-retrieval-measure/` | nesso Eval retrieval | [46804363838](https://github.com/lorenzocaprari/nesso/actions/runs/46804363838) | `schedule` | `main` @ `e9b9157389ef0f07fd4e84f8e8a6e11f4a0beb65` | 2 Dec 2026 03:41–03:52 | AMD EPYC 9V74 80-Core Processor, 4 CPUs | `eval-retrieval-measure` (9 Dec 2026 03:52) |

- The eval measure files ran nesso mode `auto` with `NESSO_THREADS=1` and 3 repeats, next to
  BM25 and grep in the same job (`measure-summary.md`). The quality reports in `eval-retrieval/`
  come from that same job.
- There is no `scorecard-smoke-*/` folder. The latest Scorecard smoke run,
  [46319381153](https://github.com/lorenzocaprari/nesso-bench/actions/runs/46319381153) (29 Nov
  2026), scored nesso 0.3.1 and is already in [`../0.3.1/`](../0.3.1/README.md).

## Caveats

- **These jobs built the checkout, they did not fetch the published Release binary.**
  `real-log.json` records `sha` `e9b91573…` and `binary` `build/Release/src/nesso`. That SHA is
  the v0.4.0 tag, and the job log shows `NESSO_VERSION` empty, so the workflow compiled
  `build/Release/src/nesso` from this commit. The binary is not a downloaded Release asset.
- **`real-log.json` has four cases: hdfs-v1 and thunderbird, at 1 and 8 threads.** It has no
  bgl case. Those cells on the progress page say "not yet measured".
- `eval-retrieval/all_2k.json` and `formats.json` have no version field. They come from the same
  job as `needle.json` and `needle_thunderbird.json`, which record `nesso.version`
  `0.4.0+ge9b9157389ef`.
- **The two runs used two different runner CPUs.** Timings are not comparable across folders,
  runners, or days. Only ratios inside one job mean anything: nesso against BM25 and grep in
  `eval-retrieval-measure/`.
- The JSON files and `measure-summary.md` are byte-identical to the artifacts.
- This folder sits outside `results/ci-smoke/`, so the weekly trend does not read it as history.

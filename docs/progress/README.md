# CI progress per release (development-only)

**Development-only. Do not publish or quote as a benchmark result.** These pages are rendered
from CI reports of shared GitHub-hosted runners, which are too noisy to publish timings
([results policy](../../README.md#results-policy)). Published results come only from the fixed
benchmark machine ([CONTRIBUTING.md](../../CONTRIBUTING.md)) and go in `docs/results/`.

Each page shows one nesso release, beside v0.3.1 and the previous release once those reports
exist: real-log index and query time, lines/s, peak RSS, and corpus size against the raw log;
retrieval quality on the eval suites; competitor quality margins; and speed ratios against
keyword tools timed in the same job. Every figure comes from a committed result file. A report
that is not committed yet is shown as "not yet measured".

| Page | Release | Reports |
| --- | --- | --- |
| [0.4.0.md](0.4.0.md) | nesso v0.4.0 | [`results/ci-baseline/0.4.0/`](../../results/ci-baseline/0.4.0/README.md) |
| [0.3.1.md](0.3.1.md) | nesso v0.3.1 | [`results/ci-baseline/0.3.1/`](../../results/ci-baseline/0.3.1/README.md) |

## Rendering a page

The pages are generated; do not edit them by hand. Each ends with the command that renders it:

```bash
scripts/ci-progress-render 0.4.0=results/ci-baseline/0.4.0 0.3.1=results/ci-baseline/0.3.1
scripts/ci-progress-render 0.3.1=results/ci-baseline/0.3.1
```

To add a release, commit its CI reports in a folder laid out like `results/ci-baseline/0.3.1/`
(with a README naming the runs), then render its page with that folder first and the older
releases after it, for example
`scripts/ci-progress-render <VERSION>=<its folder> 0.4.0=results/ci-baseline/0.4.0 0.3.1=results/ci-baseline/0.3.1`,
and add a row above. `bash scripts/test` fails when a committed page differs from a fresh render. See
[CI progress per release](../eval.md#ci-progress-per-release) in `docs/eval.md`.

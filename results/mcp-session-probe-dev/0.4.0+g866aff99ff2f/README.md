# MCP session probe and grep trace: 0.4.0+g866aff99ff2f

Development-only and report-only, not a published result.

- **Build.** nesso `main` at `866aff9` (`0.4.0+g866aff99ff2f`), the amd64 `.deb` of a scheduled Package run, unpacked, not installed. The same binary as [`results/dev-scorecard/0.4.0+g866aff99ff2f/`](../../dev-scorecard/0.4.0+g866aff99ff2f/).
- **Machine.** A cloud container: 4 logical CPUs (Intel Xeon @ 2.10GHz), 16 GB RAM, Linux. Not the reference laptop, so compare the numbers here only with each other.
- **Inputs.** The BGL windows `4100001:100000` and `3200001:1000000` from `scripts/fetch-loghub`, checked against its pins.

## Probe

`report.json` and `report.md` come from:

```bash
scripts/mcp-session-probe --binary nesso --model-dir <model dir> --sizes 100k,1m --repeats 3
```

The tables show the median of 3 passes. Step `g` is skipped because neither query file has a dev query that is one token with a digit or an underscore.

At 1,000,000 lines, a `grep` call takes 16.9 to 20.2 s inside one `nesso mcp` process, and an exact repeat takes 16.9 to 18.7 s. So a repeat costs nearly as much as the first call. At 100,000 lines the same calls take 1.9 to 3.3 s. `search` on a prebuilt corpus takes 2.4 to 2.6 s at 1M lines. Peak RSS of the resident process rises from 913 MB after the first call to 1,161 MB by the end of the sequence; nesso keeps no state between calls.

## Trace

`grep-trace.jsonl` holds one `NESSO_TRACE=1` line from each of 3 command-line runs per window of:

```bash
nesso grep "job launcher could not fork helpers while loading the topology layout" <window> --model-dir <model dir>
```

The query is `appchild_sym` from `test/eval/needles/bgl.jsonl`, the first query of the probe. Medians of the 3 runs:

| window | parse s | embed s | lexical s | rank s | stage sum s | peak RSS MB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 100k | 0.95 (32%) | 0.53 (18%) | 1.44 (49%) | 0.05 (2%) | 2.98 | 256 |
| 1m | 9.67 (39%) | 1.02 (4%) | 13.47 (54%) | 0.58 (2%) | 24.76 | 911 |

`lexical` is the BM25 build over every line plus its scoring; `rank` is fusion, sorting, the top-k cut and the rows. At 1M lines the 3 parse times range from 7.2 to 10.6 s. The stage sums are higher than the probe's per-call wall time. The trace runs are separate command-line processes, with their own output and defaults, so read their shares, not their totals, next to the probe.

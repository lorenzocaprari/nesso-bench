# MCP session probe, before and after the grep cold-path changes: 0.5.0+g5031f89faf73

Development-only and report-only, not a published result.

- **Build after.** nesso [#451](https://github.com/lorenzocaprari/nesso/pull/451) (one tokenization per `grep` line, BM25 terms interned in one buffer) with one more commit on top that skips the model in `grep --mode lexical` when a line has a BM25 hit. Built from source in the nesso build image. The version string, `0.5.0+g5031f89faf73`, was fixed when the build was configured on #451's first commit; the binary also holds the lexical commit.
- **Build before.** nesso `main` at `866aff9` (`0.4.0+g866aff99ff2f`), built from source in the same image. Its reports are in [`baseline-0.4.0+g866aff99ff2f/`](baseline-0.4.0+g866aff99ff2f/).
- **Machine.** A cloud container: 4 logical CPUs (Intel Xeon @ 2.30GHz), 16 GB RAM, Linux. The two builds ran one after the other on the same machine. The earlier record in [`../0.4.0+g866aff99ff2f/`](../0.4.0+g866aff99ff2f/README.md) used the same `866aff9` code on another container and is about twice as slow, so compare the numbers here only with each other.
- **Inputs.** The BGL windows `4100001:100000` and `3200001:1000000` from `scripts/fetch-loghub`, checked against its pins.

Both reports come from:

```bash
scripts/mcp-session-probe --binary <nesso> --model-dir <model dir> --sizes 100k,1m --repeats 3
```

The tables show the median of 3 passes. Step `g` is skipped, as in the earlier record. Every result is identical between resident and fresh calls in both builds.

## Results

Sums of the per-call medians (call seconds):

| window | build | resident s | fresh s | max peak RSS resident MB |
| --- | --- | ---: | ---: | ---: |
| 100k | before | 7.80 | 10.14 | 294.7 |
| 100k | after | 6.45 | 10.02 | 278.0 |
| 1m | before | 58.34 | 61.40 | 1,019.7 |
| 1m | after | 45.23 | 49.33 | 911.1 |

- At 1,000,000 lines a `grep` call takes 4.7 to 6.1 s after, against 5.6 to 8.3 s before, and the session is 22% shorter.
- Step `e` (`mode: lexical`) is the one that no longer loads the model: at 100k it is 0.46 s resident and 0.55 s fresh with a fresh peak RSS of 72 MB, against 0.99 s, 1.33 s and 255 MB before.
- A repeated `grep` still costs about as much as the first call in both builds: at 1M lines the exact repeats (`b`, `h`) are 5.97 and 5.98 s after, against 6.09 s for the first call. Nothing of an earlier call is reused.
- The resident process still grows over the session without reusing anything: from 749 MB after the first call to 911 MB at the end at 1M lines (before: 885 to 1,020 MB).
- At 100k the resident `grep` calls are faster than fresh ones: a ratio of 0.60 to 0.70 for the grep repeats after, 0.74 to 0.80 before. The gap is probably the model load, which a fresh call pays and the resident process has already done.

## Not measured here

How much memory a kept, prepared `grep` state (the parsed distinct lines, the BM25 index and the vectors) would take for one file. The probe measures peak RSS per call, not the size of a state nesso does not keep yet.

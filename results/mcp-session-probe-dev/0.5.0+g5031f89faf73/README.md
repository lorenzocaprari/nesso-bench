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

## Size of a prepared `grep` state

How much memory a kept, prepared `grep` state would take, measured once on nesso `main` at `b31f84b` (0.5.0 code plus #451 to #454) with a temporary, uncommitted probe in `Nesso::Grep`. The probe read the heap in use (`mallinfo2().uordblks`) just before and just after the read pass (`ScanFiles`), and counted the lines kept, the distinct texts and their bytes. In hybrid and lexical mode the read pass keeps every line and builds the BM25 index, so that heap difference is the query-independent state a later call could reuse, without the vectors. The vectors are the distinct count times 384 floats of 4 bytes. Same 4-CPU container as above, one run each.

> **Correction.** The column "lines, texts and BM25 index" below under-counts. `mallinfo2().uordblks` leaves out blocks that malloc maps with `mmap` (`hblkhd`), and the large BM25 vectors are such blocks. Measured again around `Nesso::PrepareGrep` on the nesso change that keeps this state between calls ([nesso #458](https://github.com/lorenzocaprari/nesso/pull/458)), with `uordblks + hblkhd`, a prepared BGL state holds **75.2 MB at 100k lines and 654.1 MB at 1M lines**. The state's own size estimate (`PreparedGrep::ApproxBytes`) gives 74.2 MB and 641.4 MB. At 1M lines the BM25 index alone is 411 MB: 1,835,077 distinct terms, and 28.9 million postings in a buffer of 33.5 million. The OTLP row was not measured again and under-counts in the same way. The original table stays as recorded.

| input | lines | distinct texts | lines, texts and BM25 index (hybrid, lexical) | vectors | dense-mode cold path keeps | peak RSS of a hybrid call |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BGL 100k | 100,000 | 278 | 41.6 MB (corrected: 75.2 MB) | 0.4 MB | 0.5 MB (1,224 lines) | 245 MB |
| BGL 1m | 1,000,000 | 431 | 255.6 MB (corrected: 654.1 MB) | 0.7 MB | 0.7 MB (2,040 lines) | 767 MB |
| OpenTelemetry demo OTLP (`--json-field body`) | 83,219 | 257 | 55.6 MB (under-counted, not measured again) | 0.4 MB | 4.0 MB (893 lines) | 333 MB |

- The state is per line, not per distinct text: about 650 bytes per line at 1M BGL lines, counting mapped blocks. Each kept line is a 64-byte record plus its text and its BM25 postings, and BGL's many numeric and hex tokens make a large BM25 vocabulary. The vectors are under 1 MB on all three inputs, because the masked templates deduplicate these logs to a few hundred distinct texts. A log of mostly unique texts would add about 1.5 KB of vectors per distinct text.
- With the corrected size, a kept state at 1M lines is close to the peak RSS of a hybrid call (767 MB), not a third of it. Most of the peak is the state itself, and it stays resident after the call.
- Every-line keeping costs the most after a dense call, whose cold path keeps only its candidates (0.5 to 4.0 MB here).

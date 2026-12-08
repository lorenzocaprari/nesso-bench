# Retrieval evaluation seeds

`queries/*_2k.jsonl` are **seed** query sets for `scripts/eval-retrieval`. Each file
has about five queries in each class (`exact_id`, `paraphrase`, `cause`) against one
pinned Loghub 2k sample (HDFS, BGL, Thunderbird, OpenSSH, Linux, Apache), plus the
log-shape and held-out groups described below.

A query sets exactly one of `relevant_lines` (1-based LineIds) or `relevant_events`
(Loghub EventIds from the matching `*_2k.log_structured.csv`). Exact-ID seeds use
`relevant_lines`. Paraphrase and cause seeds use `relevant_events`. The script
rejects both, neither, the old `relevant` key, a duplicate id, and an event that does not occur in the structured CSV. Each listed line must exist in
the log and contain the query as a whole token (`blk_123` does not match inside
`blk_1234`). The structured CSV row count must equal the log line count so LineId
matches nesso's 1-based lines, including a final line with no trailing newline.

The relevant set R is those lines, or every line whose EventId is listed. Scores
use binary gains on lines:

- recall@10 = |top 10 ∩ R| / min(10, |R|)
- MRR = 1 / rank of the first line in R (0 if none)
- nDCG@10 = DCG@10 / IDCG of min(10, |R|) relevant lines

## Dev and test queries

A query line may set `"split":"dev"` (the default) or `"split":"test"`. Tune nesso
on the dev queries (`eval-retrieval --split dev`) and keep the test queries for
reporting (`--split test`; the default `all` scores both). Test queries are
frozen: the digest of every one is committed in `test-split.sha256`, and
`scripts/check-test-split` (run by `scripts/test`) fails when one is edited, moved,
added, or dropped. A deliberate change is made visible with
`scripts/check-test-split --update`, and the commit message says why. A report row
for a test query carries `"split":"test"`. Each 2k file freezes its `*_05` query of
each class; needle files can use the same field.

HDFS_2k has only 14 event templates, and four of them cover about 300 lines or
more, so its paraphrase and cause queries are written two per event (ten events).
Queries on the same event are not independent evidence, and the pooled interval
treats them as if they were. The events E6, E8, and E13 are the test events: both
phrasings of each are in the frozen split, so no test event is also tuned on.

Linux_2k has 118 templates, so its 20 new paraphrase and cause queries each use a
different event, one phrasing per class (E36, E89, E4, E107, E46, and E88 are the
test events). Its exact-ID queries are PIDs, IP addresses, and other tokens that
occur on exactly one line.

OpenSSH_2k has 27 templates, and several of them differ only in the account or the
reason (the PAM failure variants), which a query cannot tell apart, so those are left
out. Its 20 new paraphrase and cause queries cover 16 events; E24, E9, E2, and E5 have
two phrasings each, so those are not independent. E8, E14, E11, E26, and E2 are the test
events. Its exact-ID queries are ports (one line each), IP addresses, and user names
that occur on 2 to 8 lines, all of which are listed as relevant.

Thunderbird_2k has 149 templates, so its 20 new paraphrase and cause queries each use a
different event, one phrasing per class (E7, E8, E44, E74, E24, and E132 are the test
events). Its exact-ID queries are PIDs, hex addresses, identifiers, and IP addresses
that occur on one to five lines, all listed as relevant. Many Thunderbird events are
near-duplicates of each other (the InfiniBand sweep lines, the DHCP lines); the queries
use only ones a phrasing can tell apart.

BGL_2k has 120 templates, so its 20 new paraphrase and cause queries each use a different
event, one phrasing per class (E60, E51, E82, E101, E111, and E41 are the test events).
Its exact-ID queries are 8 hex addresses and 6 microsecond timestamps on one line each,
4 identifiers, and 2 node locations on two lines each, all listed as relevant. Many BGL
events differ only by a register name (the `program interrupt` and `machine check`
families), so only ones a phrasing can tell apart are used.

Apache_2k has only 6 event templates (three of them cover 1,944 of its 2,000 lines),
so it cannot support 25 independent paraphrase or cause queries. It gets 12 new ones per
class (two more phrasings of each event, 17 in all), and they are strongly correlated:
the pooled interval overstates what 17 queries show. E6 is its only test event. Its
exact-ID queries are 12 child PIDs and 8 client IP addresses, each on one line.

Hadoop_2k, OpenStack_2k, and HealthApp_2k (`all-formats`) are written the same way, with 12
queries per class each and no seed queries before them. Their test events are E108, E28,
E99, E39 (Hadoop), E40, E43, E29, E33 (OpenStack), and E31, E73, E69, E5 (HealthApp), and
the last four exact-ID queries of each. Events that differ only in a number or a register
name are not used. OpenStack has 43 templates and Hadoop and HealthApp 114 and 75, so
paraphrase and cause queries each use a different event.

## Held-out systems

Spark_2k, Zookeeper_2k, HPC_2k, Windows_2k, Mac_2k, Android_2k, and Proxifier_2k
(`all-heldout`) are the held-out group: Loghub systems nesso has never been tuned on, so
they show whether ranking rules fitted to the nine systems above generalise. Every query
in their files is `"split":"heldout"`. **They are scored only at release, never while
tuning**: `eval-retrieval --dataset all-heldout --split heldout`. The default `all` and
`dev` runs skip them, and `eval-retrieval` refuses a held-out dataset without
`--split heldout`. They are frozen like the test queries, in their own digest,
`heldout-split.sha256`, which `scripts/check-test-split` checks; any edit, relabel, move,
or drop fails until `--update` and a commit that says why.

The queries were written from each log and its Loghub templates only, without running
nesso. Each file has 12 exact-ID queries (session, task, block, and package ids, hex
addresses, ports, PIDs, and timestamps that occur on one to five lines; every line
holding the token is listed) and one paraphrase and one cause per event. Events that
differ only in a number, a verb, or a state word (Spark's two broadcast-read lines,
Zookeeper's `Closed socket` pair, HPC's `not responding` and `not-responding`, Windows'
two `CBS_E_MANIFEST_INVALID_ITEM` lines, Mac's `Location icon` and `Captive` states,
Android's suspend-blocker acquire and release) are not used.

| file | exact_id | paraphrase | cause | events |
| --- | ---: | ---: | ---: | --- |
| `spark_2k.jsonl` | 12 | 12 | 12 | E19, E10, E25, E1, E18, E35, E12, E23, E32, E7, E22, E26 |
| `zookeeper_2k.jsonl` | 12 | 12 | 12 | E15, E12, E6, E49, E5, E14, E23, E19, E46, E31, E21, E43 |
| `hpc_2k.jsonl` | 12 | 12 | 12 | E10, E9, E40, E13, E27, E44, E35, E14, E26, E24, E37, E20 |
| `windows_2k.jsonl` | 12 | 12 | 12 | E21, E24, E49, E19, E14, E25, E8, E50, E48, E37, E23, E29 |
| `mac_2k.jsonl` | 12 | 12 | 12 | E188, E323, E305, E318, E313, E202, E293, E110, E296, E338, E28, E44 |
| `android_2k.jsonl` | 12 | 12 | 12 | E101, E117, E75, E152, E106, E98, E73, E118, E25, E142, E149, E105 |
| `proxifier_2k.jsonl` | 12 | 8 | 8 | E1 to E8 |

Proxifier_2k has only 8 templates (two of them cover 1,901 of its 2,000 lines), so it
gets one paraphrase and one cause for each, 8 per class. Paraphrase and cause queries on
the same event are not independent evidence.

## Multi-line records

Single-line search sees an exception message and its stack frames as separate lines. The
two trace datasets (`all-multiline`: `java-traces` and `python-traces`) measure what that
loses. `scripts/gen-multiline` writes two synthetic service logs of 2,000 lines each,
`JavaTraces_2k.log` and `PythonTraces_2k.log`, with a structured CSV beside each. Nothing is
downloaded or collected: the generator uses fixed integer seeds and the standard library, the
output is byte-identical on every run, and the sha256 of every output file is committed in
`multiline-logs.sha256`. `eval-retrieval` generates the files into `build/bench` when they are
missing and refuses a file whose checksum differs. The packages, modules, hosts, and
addresses are invented (`com.example.*`, `orders/`, `*.example`, private and documentation
IP ranges).

Each file has 100 error records (10 kinds, 10 records each) mixed with about 1,000 one-line
application messages, several of which read like the error headers (an "order export
completed" line next to a failed order update). The Java records follow the logback layout: the
timestamped message, the exception line, `\tat` frames, `Caused by:` lines, and `\t... N more`.
The Python records follow the logging layout: the timestamped message, `Traceback (most recent
call last):`, `File` and code lines, the exception line, and the two chain sentences ("The above
exception was the direct cause of..." and "During handling of the above exception..."). Blank
separator lines are left out so line numbers stay aligned. Every record has a trace id on its
header line and one value (an address, a path, an account id) that appears only on a later
line, such as a `Caused by:` line or the last exception of a chain.

Labels. Every line of a record has that record's EventId in the structured CSV (`T0001`,
`T0002`, ...; one-line messages have `N01`, ...), so the queries use `relevant_events`, and the
relevant set is every line of the matching records. `relevant_lines` could not hold that: it
requires each listed line to contain the query token, which a stack frame does not. The
`exact_id` class is not tied to `relevant_lines`, so record-level exact-ID queries use events too.
Recall@10 is then the share of the record (at most 10 lines) a search returns, and MRR is
whether it found any line of the record. A search that returns only the `Caused by:` line gets
MRR 1 and a low recall; one that returns the whole record gets both high. A record-level metric
is not computed yet, so a result that returns ten lines of one record and one that returns lines
of ten records score alike on recall.

Each file has 32 queries, all `"split":"multiline"`:

| class | count | what it asks |
| --- | ---: | --- |
| `exact_id` | 12 | five values that appear only on a later line of one record; three frame method names (every record whose frames name the method); two trace ids from the header line; two one-line ids (`relevant_lines`, the single-line control) |
| `paraphrase` | 10 | the outer message in other words, one per record kind |
| `cause` | 10 | the root cause in plain words (nine causes; the network timeout is asked twice, so those two are not independent) |

The queries are written from `test/scripts/gen_multiline_test.py` and the generator's own
truth file, and a test rebuilds both files from them, so no label is counted by hand. They are
scored only at release, like the held-out group: `eval-retrieval --dataset all-multiline
--split multiline`. The default and `dev` runs skip them, and `eval-retrieval` refuses a trace
dataset without `--split multiline`. They are frozen in `multiline-split.sha256` by
`scripts/check-multiline-split` (run by `scripts/test`); any edit, relabel, move, or drop fails
until `--update` and a commit that says why. They are separate from `heldout-split.sha256`.

`bundle.jsonl` scores the support bundle (`scripts/build-bundle`): 54 queries, each one of a
2k system's queries unchanged (the id names the system), two dev queries and the frozen
fifth per class and system. Exact-ID labels are every line of the concatenated bundle that
holds the token, so a number that two systems share is relevant in both; event ids are
prefixed by their system. Queries with a near twin in another system (a login session
closing, for instance) are not used, because the label would count the twin as wrong.

`hdfs-2k-json` (`scripts/derive-json`) has no query file of its own: it scores `hdfs_2k.jsonl`
against the same sample written as JSON lines, one object per line, so line ids and labels are
unchanged and a score difference comes from the format.

These seed sets are for local development and CI-free smoke scoring. They are
**not** the published retrieval benchmark; the full public set comes later from
Product.

```bash
./scripts/fetch-loghub --dataset all-2k
python3 scripts/eval-retrieval --dataset all-2k --out build/eval/all_2k.json
```

Keyword baselines (`--engine grep`, `ripgrep`, `bm25`), the optional DIY semantic baseline (`--engine diy-faiss`), the optional XERJ baselines (`--engine xerj`, `xerj-neural`), the optional OpenSearch baselines (`--engine opensearch`, `opensearch-knn`), and the semantic-grep CLIs (`--engine ck`, `vecgrep`) reuse these seeds and the same line metrics. See [docs/eval.md](../../docs/eval.md) for setup, fairness notes, and query rules. Those paths are local or per-release, not Pipeline or nightly.

`needles/*.jsonl` are the needle benchmark queries: one `keyword` and one `symptom` query per alert category, with no relevance labels in the file. Relevance comes from the administrators' alert tags in the Loghub 2.0 windows that `scripts/fetch-loghub --window` writes. See [docs/eval.md](../../docs/eval.md#needle-benchmark).

## OpenTelemetry demo faults

`otel-demo/` holds the pins, fault rules and capture manifest of a dataset of OTLP JSON and
container logs from the OpenTelemetry demo with injected faults. The capture (2026-12-04, hosted
runner, development-only, release `data-demo-faults-v2`) is a release asset: `python3 scripts/fetch-otel-demo` downloads it and
`python3 scripts/derive-otel-demo-labels` writes the log files and `labels.json` under
`build/bench/otel-demo/`. `otel-demo/queries/otel_demo.jsonl` has 24 queries, one JSON object per
line, `{"id", "class", "query", "fault", "split"}`, where `fault` names an entry in
`otel-demo/faults.json` and the relevant lines come from `labels.json`: the fault's labeled
lines, or for `exact_id` only those that contain the token. An empty set for a file means the
query is not scored on that file. Six faults have queries; `intl-shipping-slowdown` left no lines
and has none. The volume per fault is small. `scripts/eval-retrieval --dataset all-otel-demo --split dev` scores it on both files. The test queries and the fault rules are frozen by `scripts/check-otel-demo-split` in
`otel-demo-split.sha256`. See [docs/eval.md](../../docs/eval.md#opentelemetry-demo-with-injected-faults).

`otel-demo/tasks/*.jsonl` holds the scripted agent tasks for `scripts/eval-agent-tasks`, which compares
`nesso mcp` with grep on fixed tool calls and no language model. It is empty until a capture is
committed, and it is kept apart from `queries/` so the frozen digest does not cover it. The task format
is in [docs/eval.md](../../docs/eval.md#agent-tasks).
`scripts/eval-agent-llm` runs the same tasks with Claude Code as the agent; it calls a model and never runs in CI
([docs/eval.md](../../docs/eval.md#agent-benchmark-with-a-language-model)). Development-only reports of the dev-split runs are in [`results/agent-llm-dev/`](../../results/agent-llm-dev/).

## Hard agent tasks

`hard/` holds queries, faults, source pins and generated task files for the hard agent tasks: paraphrased and "unknown token" questions on the full OpenTelemetry demo capture and a labelled 100,000-line BGL window, where no query word occurs in the lines it is about. The test queries, faults and pins are frozen by `scripts/check-hard-split` in `hard-split.sha256`. See [docs/eval.md](../../docs/eval.md#hard-agent-tasks).

## Long-log agent tasks

`long-log/` holds the queries, faults, source pins and generated task file for the long-log agent tasks: the 27 symptom queries of `needles/bgl.jsonl` asked of a labelled 1,000,000-line BGL window (the `bgl-needle-1m` window), where a query's relevant lines are every line the administrators tagged with its alert category. `queries/long_log.jsonl` and `faults.json` are written from the needle file by `scripts/derive-hard-labels --write-long-log-inputs` and all tasks are `dev`. The symptom queries are not checked for shared words, so grep may find them easier than the hard set. See [docs/eval.md](../../docs/eval.md#long-log-agent-tasks).

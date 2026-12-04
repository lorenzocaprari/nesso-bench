# Method and limits

What these results can and cannot show, and the rules that keep them honest. The how-to
for each tool is in [eval.md](eval.md).

## Rules

1. **Tune on dev, report on test.** A query line has a `split`, `dev` (the default) or `test`.
   Change nesso's ranking while looking at dev queries only (`eval-retrieval --split dev`).
   Test queries are frozen: `test/eval/test-split.sha256` holds a digest of all of them, and
   `scripts/test` fails when one is edited, moved, added, or dropped. A deliberate change goes
   through `scripts/check-test-split --update` and the commit message says why. Do not read
   test results while changing the ranking.
2. **Queries are fixed before scoring.** Do not add, reword, or relabel a query after seeing
   where nesso loses; that fits the benchmark to the product. A new query set is written and
   reviewed before it is scored, and a query that turns out to be wrong is removed for every
   engine, with the reason in the commit.
3. **Losses are published.** The rendered scorecard lists every row where another ranker beats
   nesso's headline mode with a 95% interval entirely below zero (`eval-results-render`,
   "Where nesso loses"), per system and pooled. An engine that cannot finish a task under the
   memory cap or the time limit is listed as that outcome, not dropped.
4. **A tie is a tie.** The margin carries a paired bootstrap interval. `win` or `loss` means the
   interval excludes zero; `tie` means this query set cannot tell the two apart, not that
   they are equal. Claims in text must match the verdict column.
5. **Everyone gets the same inputs.** Same logs, same queries, same k, same machine. Tools and
   models are pinned by version or commit and checked by checksum; setups are in
   [eval.md](eval.md). Where an engine runs as shipped with its own model, the page says so,
   because a loss there can come from the model and not the ranking.
6. **Numbers carry their provenance.** Published quality and speed come from the released nesso
   binary (`install-nesso`) on one fixed machine, never from a laptop or a hosted runner, with the
   machine, tool versions, and model digests recorded beside them.
7. **Nondeterminism is shown, not hidden.** An engine whose rankings change between runs is
   scored several times (`--quality-repeat`); the report keeps the median run and the spread,
   and the page marks it.
8. **Held-out systems are scored only at release, never while tuning.** Seven Loghub 2k systems
   that the dev and test sets do not touch (Spark, Zookeeper, HPC, Windows, Mac, Android, and
   Proxifier; `--dataset all-heldout`) carry `"split":"heldout"` on every query. Test queries
   share their nine systems with the dev queries nesso is tuned on, so they cannot show whether
   ranking rules fitted to those systems carry over to logs nesso has never seen; the held-out
   group can. It is scored with `eval-retrieval --dataset all-heldout --split heldout` when a
   release is measured, and at no other time: not during tuning, not to pick between two ranking
   changes, and not to debug a loss. The default (`all`) and `dev` runs never include it, and
   `eval-retrieval` refuses a held-out dataset without `--split heldout`. Its queries were written
   from the logs and Loghub's templates without running nesso, and they are frozen like the test
   queries: `test/eval/heldout-split.sha256` holds their digest and `scripts/check-test-split`
   fails on any edit. Once a release result on them is read, ranking changes that follow are
   informed by it, so a large change after that should be checked on a new held-out group.

9. **Multi-line traces are synthetic and scored only at release.** Loghub's samples are almost
   all single-line, so they cannot show what a search loses on a record that spans lines: an
   exception message on one line, and its frames and `Caused by:` or chained-exception lines
   below it. `scripts/gen-multiline` writes a Java and a Python service log with such records
   mixed into one-line messages (`--dataset all-multiline`). The data is generated from fixed
   seeds, not collected, with invented package, module, and host names, and its sha256 is
   committed; `eval-retrieval` refuses a copy that differs. Its queries (`"split":"multiline"`)
   were written from the generator's ground truth without running nesso, are scored with
   `eval-retrieval --dataset all-multiline --split multiline` when a release is measured and
   at no other time, and are frozen in `test/eval/multiline-split.sha256` by
   `scripts/check-multiline-split`. The default and `dev` runs never include them.

## Limits

- **Who wrote the queries.** The Loghub 2k query sets and their phrasings were written by the
  nesso project. Exact-ID labels are checked against the log (a listed line exists and contains the
  identifier as a whole token), and event labels are Loghub's own template assignments from the
  structured CSV, but the choice of what to ask is ours. The needle windows are different: relevance is the alert category the system
  administrators tagged, not our judgement. Independent review or additional queries from
  outside the project would make the quality claims stronger, and would be stated here.
- **Synthetic traces are cleaner than real ones.** The multi-line logs (rule 9) have ten record
  kinds per language, tidy formats, and values that are unique by construction. Real traces are
  messier, so these numbers show what single-line search loses on records that span lines, not how
  nesso ranks production logs. They are scored by line, so a result that returns ten lines of one
  record is not told apart from one that returns lines of ten records.
- **Small sets and correlated queries.** Most classes have few queries, so many margins are ties.
  Queries on the same event or alert are not independent evidence, and the pooled interval treats
  them as if they were, so it is narrower than it should be for datasets with few templates
  (HDFS_2k has 14).
- **Public data.** Loghub logs are public, and the embedding models in several engines were
  probably trained on text like them. That affects every engine that uses a model, not only nesso.
- **Log shapes covered.** The sets are single-line plain-text logs: three in syslog format
  (Linux, OpenSSH, Thunderbird), HDFS, BGL, and Apache error logs, and, as a separate group,
  Java log4j lines with long identifiers and exceptions (Hadoop), request-id API and compute
  lines (OpenStack), and pipe-delimited app lines (HealthApp). The held-out group (rule 8) adds
  Spark executor and Zookeeper log4j lines, HPC cluster event records, Windows CBS servicing
  logs, macOS syslog, Android logcat, and Proxifier connection lines. One small dataset, the support
  bundle, puts six of the first group in a directory with `.gz`, `.tar`, `.tgz`, and `.zip`
  files; it scores quality only, and the other engines read it decoded, so it does not show
  nesso's advantage of skipping extraction. Loghub has no JSON logs, so the one JSON dataset
  is HDFS_2k rewritten by us as flat JSON lines with a `message` field, with the same labels;
  nested objects and other schemas are not covered. Multi-line records such as stack traces,
  and container and journald output, are not covered either. Results say nothing about these
  shapes.
- **One machine type.** Speed and memory hold for the machine in `machine.json`. Other CPUs,
  memory sizes, and disks will differ; the run-to-run spread on that machine is measured and
  published before any regression threshold is set from it.
- **Fixed settings.** Competitors run at their defaults, with the exceptions listed in
  [eval.md](eval.md). A tuned deployment of another tool could do better than the default one
  measured here.
- **Versions age.** Results describe the versions listed on the page. Competitor releases change;
  a result is not a claim about a later version.

## Reproducing a result

`scripts/scorecard --nesso-version VERSION` runs the whole comparison on one machine and writes
raw reports, `machine.json`, and `status.json`; `scripts/eval-results-render` turns them into the
page. Every download is checked against a pin in the repository. Anyone can rerun it, and a
difference of more than the measured run-to-run spread is worth reporting as an issue.

## Event-group ranking prototype

<!-- event-group-prototype:start -->

This section was written, and committed on its own, before any score of the prototype was
computed. It is a prototype to decide whether a later product command is worth building. It
makes no quality claim, sets no pass bar, and its numbers are development-only: they come from a
laptop or a hosted runner, never from the fixed benchmark machine. Do not edit the rules below
after seeing results. A change is a new section with the reason, and the old numbers stay
labelled as produced under the old rules.

The prototype asks two questions on existing Loghub inputs: does grouping log lines by event type
recover Loghub's own templates, and does a fixed criticality order put an alert group among the
first ten groups of a window. It uses no language model and no network beyond `scripts/fetch-loghub`
and the pinned nesso binary, and adds no nesso command or flag.

### Inputs

- **Grouping accuracy:** HDFS_2k, BGL_2k and Thunderbird_2k with their structured CSVs
  (`scripts/fetch-loghub --dataset hdfs-2k`, `bgl-2k`, `thunderbird-2k`). The ground truth is the
  `EventId` column. Each set is scored on its own.
- **Ranking:** the Loghub 2.0 windows `BGL_loghub2_4100001_100000` and
  `Thunderbird_loghub2_8550001_1000000` with their `.labels` files. The labels are the system
  administrators' alert tags (Oliner and Stearley, DSN 2007), `-` for no alert. The Thunderbird
  window is a development-only second set. The two sets are reported separately and never pooled.
- **HDFS is left out of the ranking check.** HDFS_v1's `anomaly_label.csv` is not fetched by this
  repository, labels whole blocks rather than lines, and would need a new pinned download. HDFS_2k
  is used for grouping accuracy only.

### Grouping accuracy

A line is exactly grouped when the lines of its group are exactly the lines of its ground-truth
template (Zhu et al., ICSE-SEIP 2019). Accuracy is the share of lines that are exactly grouped. A
line with no group, or in a group that holds a line of another template or lacks a line of its own
template, is not exactly grouped.

**Prototype grouping.** Each line is split on whitespace. A token that contains a decimal digit is
replaced by `<*>`. Lines are then clustered, in file order, with a Drain-style fixed-depth prefix
tree (He et al., ICWS 2017) with these fixed rules:

1. The tree is keyed by token count, then by the first two tokens. Where a token is `<*>`, the
   branch is the `<*>` branch. A node holds at most 100 children; once full, a new key uses the
   `<*>` branch.
2. At a leaf, the similarity of a line to a cluster template of the same length is the number of
   positions where the two tokens are equal and not `<*>`, divided by the token count. The best
   cluster wins; a tie goes to the cluster created first. The line joins it when the similarity is
   at least 0.5, otherwise it starts a new cluster.
3. When a line joins a cluster, every position where it differs from the template becomes `<*>`.
4. A line's group is the cluster it joined; later template changes do not move it.

**Nesso masked dedup keys, lower and upper bound.** Nesso 0.3.1 prints one row per masked dedup
group but does not print which lines belong to it, so the exact accuracy of its keys cannot be
read off. Two bounds are computed instead, and both are always reported; one is never shown
without the other. The true accuracy lies between them.

The inputs are the corpus built with `nesso index` from the log, and two runs of
`nesso search error -i CORPUS --json -k 100000`, once plain and once with `--group`. The query
text does not change the groups and is fixed to `error`. The plain run gives, for every line `l`,
`occ(l)`, the size of its group. The `--group` run gives one row per group with its size. For a line
`l`, let `T` be its template and `m` the number of lines of `T`.

- **Check first.** The plain run must return every line once, and for each size `s` the number of
  plain rows with `occ = s` must equal `s` times the number of groups of size `s`. Otherwise the run
  stops with an error.
- **Upper bound:** `l` counts when every line of `T` has `occ = m`. Any exactly grouped line
  satisfies this, so no exactly grouped line is left out, but a line can satisfy it without being
  exactly grouped, so it can overcount.
- **Lower bound:** `l` counts when the upper-bound condition holds and exactly one group of size
  `m` exists. All `m` lines of `T` then sit in groups of size `m`; there is a single such group, it
  has room for only `m` lines, so it is exactly `T`. A line that satisfies this is exactly grouped.

**Comparison rule.** The prototype is reported as better than nesso's masked keys on a set only when
its accuracy is strictly greater than that set's upper bound. Otherwise the report says "not shown
better". No interval, test, or pass bar is attached, and no difference is called a win.

### Ranking

The unit is a sub-window: 10,000 consecutive lines of a window, starting at the window's first
line. The BGL window has 10 and the Thunderbird window 100. Both divide evenly; a partial last
sub-window, if a later window had one, is dropped and counted in the report. Grouping runs inside
each sub-window with the prototype grouping above, so a group's size is its line count within that
sub-window.

**Severity tier of a group** is taken from its first line (lowest line number). The text is
lower-cased and split into tokens of letters, digits and underscore. The tier is the lowest-numbered
one that has a keyword among the tokens:

| Tier | Keywords |
| --- | --- |
| 0 | `fatal`, `panic`, `emerg`, `alert`, `crit`, `critical` |
| 1 | `error`, `err`, `fail`, `failed`, `failure`, `fault`, `exception`, `abort`, `denied`, `timeout` |
| 2 | `warn`, `warning` |
| 3 | none of the above |

**Order within a sub-window.** Groups are sorted by the key (tier, size, first line number), each
ascending: lowest tier first, then the rarest, then the earliest. The first line number is unique to
a group, so the order is total and no tie is left to chance. The leading groups are the first
**K = 10** of that order. K is fixed here and is not changed after seeing results.

**Hit rule.** A labelled alert group is a group that contains at least one line whose `.labels` tag
is not `-`. For every sub-window that has at least one alert-tagged line, the check is a hit when at
least one labelled alert group is among the 10 leading groups. Labels are read only after the order
is fixed and never enter it.

**Reported per set**, with the sub-window counts: hits over alert-containing sub-windows, and beside
it three context rows computed the same way:

- the expected hits for a random group order (for a sub-window with `G` groups of which `A` are
  labelled, `1 - C(G-A, K) / C(G, K)`, or 1 when `G <= K`);
- a rarity-only order (size, then first line number);
- a severity-only order (tier, then first line number).

The two sets get separate rows. The report has no pooled figure.

### Frozen constants

The script `scripts/eval-event-groups` holds the same values, and `scripts/test` fails when they
differ.

```json
{
  "digit_mask": "<*>",
  "drain_depth_prefix_tokens": 2,
  "drain_max_children": 100,
  "drain_similarity_threshold": 0.5,
  "nesso_query": "error",
  "nesso_top_k": 100000,
  "sub_window_lines": 10000,
  "leading_groups_k": 10,
  "severity_tiers": [
    ["fatal", "panic", "emerg", "alert", "crit", "critical"],
    ["error", "err", "fail", "failed", "failure", "fault", "exception", "abort", "denied", "timeout"],
    ["warn", "warning"]
  ],
  "grouping_sets": ["hdfs-2k", "bgl-2k", "thunderbird-2k"],
  "ranking_windows": ["BGL_loghub2_4100001_100000", "Thunderbird_loghub2_8550001_1000000"]
}
```

### How to rerun

```bash
./scripts/fetch-loghub --dataset hdfs-2k
./scripts/fetch-loghub --dataset bgl-2k
./scripts/fetch-loghub --dataset thunderbird-2k
./scripts/fetch-loghub --dataset bgl-loghub2 --window 4100001:100000
./scripts/fetch-loghub --dataset thunderbird-loghub2 --window 8550001:1000000
eval "$(scripts/install-nesso 0.3.1)"
python3 scripts/eval-event-groups --out build/eval/event_groups.json
```

The report has no timestamps. Two runs on the same inputs give identical bytes.
`--task grouping` and `--task ranking` run one half. The nesso binary is the pinned 0.3.1 from
`scripts/install-nesso`, or any binary named by `NESSO_BINARY`; the prototype grouping does not need it.

### Clarifications of edge cases

Added in the commit that adds the scoring code, before any score was computed. They fix cases the
rules above leave open, and change no rule.

- The 100-child cap applies to the nodes below the token-count layer; the token-count layer has no
  cap, so lines of different lengths never share a leaf.
- A line with fewer than two tokens uses the tokens it has as its prefix. A line with no tokens has
  similarity 1 to a cluster of no tokens, so all such lines form one group.
- Similarity counts only positions where the two tokens are equal and not `<*>`, as stated above, so
  a line made only of `<*>` tokens does not join an existing cluster and starts its own.
- Lines are split on `\n` only. A trailing `\r` is dropped, and a final line with no newline counts.
- `--skip-nesso` runs the prototype without the pinned binary and leaves the masked-key bounds out
  of the report.

### Limits of this prototype

- Single-line records only; multi-line stack traces are out of scope.
- The 2k samples have few templates, and BGL and Thunderbird windows have few distinct alerts per
  sub-window, so a small count of hits or misses carries little weight.
- Whole lines are grouped, including the header, as nesso does; only tokens with a digit are masked.
- Nothing here masks private data, and nothing here is a statement about a product command.

<!-- event-group-prototype:end -->

## OpenTelemetry demo faults

<!-- otel-demo-faults:start -->

The Loghub sets are old, mostly syslog-like text. The only JSON set in this repository today is HDFS_2k rewritten by us as JSON lines (`scripts/derive-json`), so its format is our guess at what a JSON logger would write, and container logs are not covered at all. The OpenTelemetry demo set closes both gaps with logs that a real service stack wrote: OTLP JSON records with severity, service, and trace ids, and the raw stdout of each container.

How the labels are made:

- The demo ships flagd feature flags that make services fail. A capture switches one flag on at a time and records the UTC start and end of the window. The fault, the flag, and the window are the label; we do not read the logs and decide.
- A mapping rule per fault says which lines count: the line's service, a minimum severity (OTLP records only; container lines have no severity), and a regex on the body, inside the window `[start, end)`. The rules and the justification for each flag come from the demo's source and are frozen with the test queries.
- Only faults that leave log lines are kept. Flags that only add latency, CPU load, or memory, and flags whose service the base compose does not run, are excluded and listed with the reason in `test/eval/otel-demo/faults.json`.
- A baseline window with every flag off is captured too, and the number of lines each rule would label inside it is reported next to the labels.

Everything the capture runs is pinned: the demo by commit SHA and every image by digest. The digests are what the 3.1.0 tags pointed to on 2026-12-02, and the capture refuses to start if the demo's `compose.yaml` names an image without a pin.

Limits:

- One application with about a dozen services of its own, driven by the demo's synthetic load generator. Its logs are not typical of any production system, and the windows are minutes long, so a fault leaves tens to hundreds of lines, not thousands.
- A rule can label a line that another cause also produces, and miss lines of the fault that the rule's regex does not match. The baseline count shows the first; nothing here measures the second.
- Hosted-runner and laptop captures are development-only. The load, and so the number of lines, depends on the machine, so a re-capture is a new dataset with a new digest, not a repeat of the same one.
- There is one capture, made on 2026-12-04 on a hosted runner and committed as a manifest plus a release asset (`scripts/fetch-otel-demo`). All seven faults have a window; `intl-shipping-slowdown` (rare) left no line in its 300-second window and has no queries. `ad-manual-gc` left 54 lines in this capture (it left none in the first capture of 2026-12-02, although a 60-second probe of that flag had seen ten; a cached flag value in the ad service's flagd client remains a theory for that miss, not a result). The capture waits for each fault's own line before it starts the window and re-switches the flag once if there is none, except for a fault marked `rare`. That wait reads the collector's OTLP file, because the container logs can lag it by up to about a minute. `scripts/eval-retrieval` scores the queries on it (`--dataset all-otel-demo`); every result from it is development-only.
- Per fault the volume is small: 20 lines (payment), 8 (lock contention), 54 (ad manual GC), 10 (payment unreachable), 17 OTLP / 34 container (cart failure), and 444 OTLP / 225 container lines (recommendation cache, where each OTLP event is written twice).

How queries are scored:

- `paraphrase` and `cause` queries: every labeled line of the fault is relevant, in each file separately.
- `exact_id` queries: only the fault's labeled lines that contain the token as a whole token are relevant. Unlabeled lines of other services with the same trace id count as not relevant, which penalizes an engine that returns them.
- A query with no relevant line in a file is not scored on that file.
- The baseline window (about four minutes, every flag off) labeled no line under any rule, so the capture shows no false labeling; the window is short, so this is a weak check.

Scripted agent tasks (`scripts/eval-agent-tasks`) use the same labels. Each task fixes one fault, one grep command, and an ordered list of `nesso mcp` tool calls, and a language model takes no part: the calls are written in advance and made in order. The tasks are written by a generator from the committed queries, one per query and dataset with a non-empty relevant set, and a task has the split of its query: the script scores `dev` by default and the `test` tasks only with `--split test`, at release (rule 1). The grep command is generated from the query and the data, not chosen by hand: the id itself for an `exact_id` query, otherwise the query's rarest token (lowest non-zero line count in that task's file, ties by lexical order), fixed-string and case-insensitive, and it returns at most the first 10 matching lines, the same number of rows as the one `search` call of the nesso arm. For each tool, it records whether a relevant line is among the returned rows (the lines the fault label marks, and for an `exact_id` query only those that hold its token), the position of the first such row, and the bytes returned to the caller as a proxy for tokens. Limits: bytes are not tokens, a fixed script is not what an agent would choose (it may call more, fewer, or other tools, or rewrite its query after a miss), and a hit means the labelled line was returned, not that a reader would understand the fault from it. The paired win, tie, and loss counts compare two tools on the same tasks and say nothing about other logs. No pass bar is set.

Agent benchmark with a language model (`scripts/eval-agent-llm`) puts Claude Code, run headless, in the loop on the same tasks and labels. The arms get the same prompt, the natural-language query of the task and the path of the dataset file, and differ in their one tool server: `nesso mcp`, or a `grep` tool over the one file; an optional third arm is the nesso arm told, in one added sentence, to call `overview` first, and an optional fourth is a single `search` tool over a lexical XERJ index of the file (BM25 `match` on the text of each line, served by a thin wrapper over a local XERJ node, not the official `xerj mcp` server, whose 24 tools and code-search default would not be a like-for-like tool surface). The XERJ arm has no semantic or neural mode, runs locally or per release only, and records the XERJ version. The agent has no built-in tool, chooses its own calls, and ends with the line numbers it cites. For each session, the script records whether a cited line is relevant and its position, whether a relevant line was in a tool result, the number of tool calls, the tokens of the session's usage, the bytes of tool results, and the time. The labels, the relevance rule, and the split are those of the scripted tasks, and `dev` is the default. Limits: the model gives different answers from run to run and the CLI has no seed, so a result is a set of repeats on one model and CLI version, not a number to quote; tokens include the CLI's own prompt and the tool descriptions; and the run is development-only and report-only, never part of CI. No pass bar is set.

<!-- otel-demo-faults:end -->

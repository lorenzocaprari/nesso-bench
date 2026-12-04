# Language-model agent runs on the hard task set with the compact overview and the xerj arm (dev split, development-only)

Reports of `scripts/eval-agent-llm` on the 28 dev-split tasks of `test/eval/hard/tasks/hard_tasks.jsonl`, with Sonnet (`claude-sonnet-5-5`), one fresh session per task and arm, one repeat, 84 sessions in all:

- `sonnet-nesso-overview-compact/`: the `nesso-overview` arm (the nesso arm told to call `overview` first) with a nesso build that has the compact `overview` result over MCP: one JSON object of at most 8 KB, the top 10 event types by default.
- `sonnet-nesso/`: the plain `nesso` arm rerun with the same build as the compact overview-first arm, so the two compare on one build.
- `sonnet-xerj/`: the `xerj` arm, one `search` tool over a lexical index of the file in a local XERJ node (`xerj v1.0.0-rc.104`, the pin of `scripts/install-competitors xerj`).

These are development-only and report-only. They are not published results: the `nesso` binary is a CI build of the main branch, not a release on the fixed measurement machine, and nothing here feeds the scorecard. The CLI exposes no seed or temperature, so the same inputs give different sessions. One repeat is not a distribution.

**Inputs.** nesso `0.4.0+gb768859df66b` (the build of the commit that added the compact `overview` result), Claude Code 2.1.330, default settings (`--max-turns` 12, `--session-timeout` 300), the same model directory as the baselines. The CI build needs a newer C library than the box's, so it ran through the libraries of the Ubuntu 26.04 packages (glibc 2.43, libstdc++ from GCC 16) loaded by an explicit loader; the binary itself is unchanged. The corpora were rebuilt with it (`--build-corpora`). The dataset and query sha256 values are in `inputs` of each `report.json` and are the ones of `../agent-llm-hard-dev/`. No session errored and none hit the turn budget.

**Baselines.** The grep and old (full-output) overview-first arms, and the first plain nesso run, are the Sonnet reports in `../agent-llm-hard-dev/`, which ran with the earlier nightly `0.4.0+gfa9ff4f97592`. The plain nesso arm was then rerun with the new build (`sonnet-nesso/`), and the compact overview-first arm is compared with that rerun as well as with the first run.

A "found" run is a run with `cited_hit`. Tokens are `input_total` (input plus cache creation and cache read). Paired wins compare one arm with another on the same task: a found line beats a miss; if both found or both missed, fewer input tokens wins.

## Sonnet, 1 repeat, 28 tasks

| arm | found | tool calls | input tokens incl. cache | output tokens | overview calls (sessions that started with it) | median input tokens | median tool calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| nesso (baseline) | 28 | 89 | 1,349,140 | 25,002 | 5 (1) | 26,651 | 2.5 |
| grep (baseline) | 24 | 193 | 1,327,336 | 29,264 | 0 | 44,409.5 | 6 |
| nesso-overview, full output (baseline) | 26 | 101 | 1,596,344 | 26,004 | 28 (28) | 45,573.5 | 3 |
| nesso-overview, compact output | 28 | 105 | 1,475,166 | 25,831 | 28 (28) | 39,234.5 | 3 |
| nesso, new build (rerun) | 27 | 92 | 1,457,614 | 26,521 | 6 (1) | 36,312.5 | 3 |
| xerj | 25 | 113 | 854,472 | 18,572 | 0 | 16,499.5 | 3 |

Two grep sessions (`hard-cause-06-bgl`, `hard-cause-17-bgl`) stopped on the turn budget with no token count, so the grep input total is understated. The grep, nesso, and old overview-first rows are the ones of `../agent-llm-hard-dev/README.md`.

Misses: nesso-overview with compact output found every task. The plain nesso rerun missed `hard-cause-13-bgl`, which the first nesso run found. xerj missed `hard-cause-11-bgl`, `hard-cause-12-bgl`, and `hard-cause-17-bgl`. Per class (found of tasks), compact overview-first: cause BGL 10 of 10, cause OpenTelemetry 4 of 4, paraphrase BGL 10 of 10, paraphrase OpenTelemetry 4 of 4. xerj: cause BGL 7 of 10 and all the others complete.

## Paired comparison

| arm | against | wins / ties / losses | found: arm only / other only / same | input tokens, arm vs other (tasks with both counts) | calls, arm vs other |
| --- | --- | --- | --- | --- | --- |
| compact overview-first | nesso, first run | 8 / 0 / 20 | 0 / 0 / 28 | 1,475,166 vs 1,349,140 (+9.3%, 28 tasks) | 105 vs 89 |
| compact overview-first | nesso, new build | 10 / 0 / 18 | 1 / 0 / 27 | 1,475,166 vs 1,457,614 (+1.2%, 28 tasks) | 105 vs 92 |
| nesso, new build | nesso, first run | 6 / 0 / 22 | 0 / 1 / 27 | 1,457,614 vs 1,349,140 (+8.0%, 28 tasks) | 92 vs 89 |
| nesso, new build | grep | 20 / 0 / 8 | 3 / 0 / 25 | 1,163,198 vs 1,327,336 (−12.4%, 26 tasks) | 92 vs 193 |
| xerj | nesso, new build | 21 / 0 / 7 | 1 / 3 / 24 | 854,472 vs 1,457,614 (−41.4%, 28 tasks) | 113 vs 92 |
| compact overview-first | grep | 18 / 0 / 10 | 4 / 0 / 24 | 1,322,183 vs 1,327,336 (−0.4%, 26 tasks) | 105 vs 193 |
| compact overview-first | full overview-first | 17 / 0 / 11 | 2 / 0 / 26 | 1,475,166 vs 1,596,344 (−7.6%, 28 tasks) | 105 vs 101 |
| xerj | nesso | 18 / 0 / 10 | 0 / 3 / 25 | 854,472 vs 1,349,140 (−36.7%, 28 tasks) | 113 vs 89 |
| xerj | grep | 24 / 0 / 4 | 3 / 2 / 23 | 638,805 vs 1,327,336 (−51.9%, 26 tasks) | 113 vs 193 |
| compact overview-first | xerj | 4 / 0 / 24 | 3 / 0 / 25 | 1,475,166 vs 854,472 (+72.6%, 28 tasks) | 105 vs 113 |

The compared token totals are over the tasks where both sessions have a token count.

## What this shows

**Compact overview-first against plain nesso.** The compact output removed the accuracy loss of the full output: 28 of 28, against 26 of 28. Against the first plain nesso run (earlier build) it used 9.3% more input tokens and 16 more calls. Against plain nesso on the same build it found one task more (28 against 27) and used 1.2% more input tokens (1,475,166 against 1,457,614) and 13 more calls (105 against 92). One repeat cannot tell a 1.2% difference from run-to-run noise: the two plain nesso runs alone differ by 8.0% in tokens and by one task. On the same build, compact overview-first matches plain nesso within that noise rather than being clearly the same or cheaper.

**The new build costs more per call.** Every session's first request with the new build is about 6,810 input tokens, against about 5,320 with the earlier nightly and about 3,500 for the xerj arm. The difference is the size of the nesso tool descriptions and schemas the CLI sends with every request: the new build's `tools/list` is 9,603 bytes, against 487 for the xerj tool. The experimental `host`, `level`, and `service` arguments add about 980 bytes to each of the three tools. That is most of the 8.0% between the two plain nesso runs.

**xerj.** On this set the lexical xerj arm found 25 of 28, below nesso (28 and 27) and above grep (24), with the lowest input-token total of every arm: 854,472, 37% below the first nesso run, 41% below the nesso rerun, and 52% below grep on the tasks where grep has a count. It made more tool calls than nesso (113 against 89 and 92) but each session was small: the median session used 16,500 input tokens against 26,651 and 36,312 for the two nesso runs. The three misses are BGL cause tasks that the nesso arm found. Most of the token gap with nesso comes from what each request carries: the xerj arm's first request is about 3,300 tokens smaller because its one tool is described in 487 bytes against 9,603 for nesso's three, and the CLI resends the tools with every request. The rest comes from the size of each result row: a nesso `search` or `grep` row is a JSON object of about 370 bytes, of which the line's text is about 37%, against about 150 bytes for a xerj `N:text` row. The `xerj` arm is keyword-only (BM25), not the neural mode, and the queries avoid the words of the relevant lines, yet agents rephrase their queries until a line matches, so the result says that a plain indexed keyword search is a strong baseline for an agent, not that xerj's search is better than nesso's.

## Caveats

- One repeat, one model; Opus was not run. A second repeat could change any of the counts by a task or two.
- The grep and full-output overview-first baselines come from a different nesso build and an earlier session of the same model. Two plain nesso runs differ by one task and 8.0% in tokens, which shows the size of run-to-run differences.
- The queries were written by us after reading the relevant lines, to avoid their words. BGL relevance is the administrators' tag. There are 12 BGL categories and 3 OpenTelemetry faults, and related queries are not independent.
- Token counts include the CLI's system prompt and the tool descriptions, which differ between the arms, and cache tokens depend on what the service had cached.
- The test split was not read.

# Language-model agent runs on the hard task set with the compact overview and the xerj arm (dev split, development-only)

Reports of `scripts/eval-agent-llm` on the 28 dev-split tasks of `test/eval/hard/tasks/hard_tasks.jsonl`, with Sonnet (`claude-sonnet-5-5`), one fresh session per task and arm, one repeat, 56 sessions in all:

- `sonnet-nesso-overview-compact/`: the `nesso-overview` arm (the nesso arm told to call `overview` first) with a nesso build that has the compact `overview` result over MCP: one JSON object of at most 8 KB, the top 10 event types by default.
- `sonnet-xerj/`: the `xerj` arm, one `search` tool over a lexical index of the file in a local XERJ node (`xerj v1.0.0-rc.104`, the pin of `scripts/install-competitors xerj`).

These are development-only and report-only. They are not published results: the `nesso` binary is a CI build of the main branch, not a release on the fixed measurement machine, and nothing here feeds the scorecard. The CLI exposes no seed or temperature, so the same inputs give different sessions. One repeat is not a distribution.

**Inputs.** nesso `0.4.0+gb768859df66b` (the build of the commit that added the compact `overview` result), Claude Code 2.1.330, default settings (`--max-turns` 12, `--session-timeout` 300), the same model directory as the baselines. The CI build needs a newer C library than the box's, so it ran through the libraries of the Ubuntu 26.04 packages (glibc 2.43, libstdc++ from GCC 16) loaded by an explicit loader; the binary itself is unchanged. The corpora were rebuilt with it (`--build-corpora`). The dataset and query sha256 values are in `inputs` of each `report.json` and are the ones of `../agent-llm-hard-dev/`. No session errored and none hit the turn budget.

**Baselines.** The nesso, grep, and old (full-output) overview-first arms are the Sonnet reports in `../agent-llm-hard-dev/`, which ran with the earlier nightly `0.4.0+gfa9ff4f97592`. The plain nesso arm was not rerun with the new build, so the comparison of the compact overview-first arm with plain nesso mixes two builds. Agents call `overview` rarely when left alone, so the difference is probably small, but it is not measured.

A "found" run is a run with `cited_hit`. Tokens are `input_total` (input plus cache creation and cache read). Paired wins compare one arm with another on the same task: a found line beats a miss; if both found or both missed, fewer input tokens wins.

## Sonnet, 1 repeat, 28 tasks

| arm | found | tool calls | input tokens incl. cache | output tokens | overview calls (sessions that started with it) | median input tokens | median tool calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| nesso (baseline) | 28 | 89 | 1,349,140 | 25,002 | 5 (1) | 26,651 | 2.5 |
| grep (baseline) | 24 | 193 | 1,327,336 | 29,264 | 0 | 44,409.5 | 6 |
| nesso-overview, full output (baseline) | 26 | 101 | 1,596,344 | 26,004 | 28 (28) | 45,573.5 | 3 |
| nesso-overview, compact output | 28 | 105 | 1,475,166 | 25,831 | 28 (28) | 39,234.5 | 3 |
| xerj | 25 | 113 | 854,472 | 18,572 | 0 | 16,499.5 | 3 |

Two grep sessions (`hard-cause-06-bgl`, `hard-cause-17-bgl`) stopped on the turn budget with no token count, so the grep input total is understated. The grep, nesso, and old overview-first rows are the ones of `../agent-llm-hard-dev/README.md`.

Misses: nesso-overview with compact output found every task. xerj missed `hard-cause-11-bgl`, `hard-cause-12-bgl`, and `hard-cause-17-bgl`. Per class (found of tasks), compact overview-first: cause BGL 10 of 10, cause OpenTelemetry 4 of 4, paraphrase BGL 10 of 10, paraphrase OpenTelemetry 4 of 4. xerj: cause BGL 7 of 10 and all the others complete.

## Paired comparison

| arm | against | wins / ties / losses | found: arm only / other only / same | input tokens, arm vs other (tasks with both counts) | calls, arm vs other |
| --- | --- | --- | --- | --- | --- |
| compact overview-first | nesso | 8 / 0 / 20 | 0 / 0 / 28 | 1,475,166 vs 1,349,140 (+9.3%, 28 tasks) | 105 vs 89 |
| compact overview-first | grep | 18 / 0 / 10 | 4 / 0 / 24 | 1,322,183 vs 1,327,336 (−0.4%, 26 tasks) | 105 vs 193 |
| compact overview-first | full overview-first | 17 / 0 / 11 | 2 / 0 / 26 | 1,475,166 vs 1,596,344 (−7.6%, 28 tasks) | 105 vs 101 |
| xerj | nesso | 18 / 0 / 10 | 0 / 3 / 25 | 854,472 vs 1,349,140 (−36.7%, 28 tasks) | 113 vs 89 |
| xerj | grep | 24 / 0 / 4 | 3 / 2 / 23 | 638,805 vs 1,327,336 (−51.9%, 26 tasks) | 113 vs 193 |
| compact overview-first | xerj | 4 / 0 / 24 | 3 / 0 / 25 | 1,475,166 vs 854,472 (+72.6%, 28 tasks) | 105 vs 113 |

The compared token totals are over the tasks where both sessions have a token count.

## What this shows

**Compact overview-first against plain nesso.** The compact output removed the accuracy loss of the full output: 28 of 28, the same as plain nesso, against 26 of 28. It did not match plain nesso on cost: 9.3% more input tokens (1,475,166 against 1,349,140) and 16 more tool calls (105 against 89), and it lost the paired token comparison on 20 of 28 tasks. Against the full-output overview-first arm it used 7.6% fewer tokens. Agents given the instruction still make the `overview` call in every session, then go on to `grep` and `search`, so the call adds a turn and its output to each session, however short it is. Put plainly: the same accuracy at a higher cost, which is not the acceptance of "the same or lower cost".

**xerj.** On this set the lexical xerj arm found 25 of 28, below nesso (28) and above grep (24), with the lowest input-token total of every arm: 854,472, 37% below nesso and 52% below grep on the tasks where grep has a count. It made more tool calls than nesso (113 against 89) but each session was small: the median session used 16,500 input tokens against 26,651 for nesso. The three misses are BGL cause tasks that the nesso arm found. The reason is not established here; one candidate is that the xerj arm has one tool with a short description, so its sessions start smaller, but the token counts include the CLI's own prompt and the tool descriptions and were not split out. The `xerj` arm is keyword-only (BM25), not the neural mode, and the queries avoid the words of the relevant lines, yet agents rephrase their queries until a line matches, so the result says that a plain indexed keyword search is a strong baseline for an agent, not that xerj's search is better than nesso's.

## Caveats

- One repeat, one model; Opus was not run. A second repeat could change any of the counts by a task or two.
- The baselines come from a different nesso build and an earlier session of the same model; the plain nesso arm was not rerun.
- The queries were written by us after reading the relevant lines, to avoid their words. BGL relevance is the administrators' tag. There are 12 BGL categories and 3 OpenTelemetry faults, and related queries are not independent.
- Token counts include the CLI's system prompt and the tool descriptions, which differ between the arms, and cache tokens depend on what the service had cached.
- The test split was not read.

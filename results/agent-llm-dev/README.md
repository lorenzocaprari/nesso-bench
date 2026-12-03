# Language-model agent runs (dev split, development-only)

Reports of `scripts/eval-agent-llm` on the 21 dev-split tasks of `test/eval/otel-demo/tasks/agent_tasks.jsonl`. Two arms, one fresh session per task, arm and repeat: the agent has only `nesso mcp`, or only `grep` through `scripts/grep_mcp_server.py`. A cited hit means one of the lines the agent returned in `{"lines":[...]}` is a labelled line of the task's fault.

These are development-only and report-only. They are not published results: the `nesso` binary is a nightly build, not a release on the fixed measurement machine, and nothing here feeds the scorecard. The CLI exposes no seed or temperature, so the same inputs give different sessions. Read every repeat, not one run.

**Inputs recorded in each report.** Nightly `nesso` 0.4.0+gfa9ff4f97592, Claude Code 2.1.330, default settings (`--max-turns` 12, `--session-timeout` 300). The dataset and query sha256 values are in `inputs` of each `report.json`.

| report | `--model` | resolved id | repeats | sessions per arm |
| --- | --- | --- | ---: | ---: |
| `sonnet-repeat3/` | `sonnet` | `claude-sonnet-5-5` | 3 | 63 |
| `opus/` | `opus` | `claude-opus-5-5` | 1 | 21 |

Three of the 42 Opus sessions (`cause-04-otlp` grep, and both arms of `cause-04-containers`) stopped when the 5-hour usage limit was reached and were rerun later the same day, 3 December 2026, after it reset. The other 39 sessions are from the first attempt. Each of those three is still one fresh session; they are not continuations of the interrupted ones.

A "found" run is a run with `cited_hit`. Tokens are `input_total` (input plus cache creation and cache read). Means are over the repeats of a full 21-task sweep. Paired wins count a nesso run against the grep run of the same task and repeat: a found line beats a miss; if both found or both missed, fewer input tokens wins.

## Sonnet, 3 repeats

| arm | found per repeat | found (mean ± sd) | tool calls (mean ± sd per repeat) | input tokens incl. cache (mean ± sd per repeat) | output tokens (mean ± sd per repeat) |
| --- | --- | --- | --- | --- | --- |
| nesso | 19, 21, 19 of 21 | 19.7 ± 1.2 (min 19, max 21) | 35 ± 3 (min 32, max 38) | 394,745 ± 31,207 (min 362,194, max 424,408) | 11,157 ± 976 (min 10,200, max 12,150) |
| grep | 20, 20, 21 of 21 | 20.3 ± 0.6 (min 20, max 21) | 55 ± 3 (min 52, max 58) | 609,763 ± 24,353 (min 581,669, max 624,855) | 12,319 ± 349 (min 11,971, max 12,668) |

Over all 63 sessions: nesso cited a fault line in 59, grep in 61. nesso used 104 tool calls against 164 (−37%) and 1,184,234 input tokens against 1,829,290 (−35%). Paired, nesso against grep: 28 wins, 0 ties, 35 losses. On accuracy alone (ignoring tokens): nesso only in 2 sessions, grep only in 4, the same in 57.

Tasks where the arms differ in how often they found the fault:

| task | nesso found | grep found |
| --- | ---: | ---: |
| exact-02-otlp | 2/3 | 3/3 |
| cause-02-otlp | 3/3 | 1/3 |
| cause-04-otlp | 2/3 | 3/3 |
| cause-04-containers | 1/3 | 3/3 |

## Opus, 1 repeat

| arm | found | tool calls | input tokens incl. cache | output tokens | median input tokens | median tool calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| nesso | 20 of 21 | 67 | 809,083 | 24,240 | 30,181 | 3 |
| grep | 21 of 21 | 70 | 899,024 | 20,343 | 23,728 | 2 |

nesso cited a fault line in 20 of 21 sessions, grep in all 21. nesso used 67 tool calls against 70 (−4%) and 809,083 input tokens against 899,024 (−10%). The medians go the other way: a typical nesso session used more input tokens (30,181 against 23,728) and more calls (3 against 2). The totals are pulled by two expensive grep sessions on `cause-04-otlp` (164,402 tokens, 9 calls) and `cause-04-containers` (151,823 tokens, 8 calls). The one nesso miss is `cause-04-otlp` (8 calls, 134,187 tokens, no labelled line cited). No session errored. Paired, nesso against grep: 6 wins, 0 ties, 15 losses, mostly because grep used fewer tokens when both found the line. On accuracy alone: the same in 20 sessions, grep only in 1.

One repeat is not a distribution. A second Opus repeat could miss a task that this one found.

## Sonnet with nesso against Opus with grep

The question these runs can start to answer is whether a cheaper model with nesso matches a stronger model with grep. On this standard set it does not, not on accuracy: Sonnet with nesso found the fault in 19.7 ± 1.2 of 21 tasks per repeat (59 of 63 sessions); Opus with grep found it in all 21, on a single repeat. Sonnet with nesso did use fewer resources: about 35 calls and 394,745 input tokens per repeat, against 70 calls and 899,024 for Opus with grep.

The comparison is uneven. Sonnet has three repeats and Opus one, so a perfect 21 for Opus may not hold on another repeat. The token counts include the CLI's system prompt and the tool descriptions, which differ between the arms, and cache tokens depend on what the service had cached. These are the standard tasks, where a capped grep often works; they do not say whether nesso finds a fault grep misses. There is no language-model run of the hard tasks in this directory.

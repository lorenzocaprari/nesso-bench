# Language-model agent runs on the hard task set (dev split, development-only)

Reports of `scripts/eval-agent-llm` on the 28 dev-split tasks of `test/eval/hard/tasks/hard_tasks.jsonl`. Three arms, one fresh session per task, arm and model: the agent has only `nesso mcp`, only `grep` through `scripts/grep_mcp_server.py`, or the nesso arm told in one added sentence to call `overview` first (`nesso-overview`). A cited hit means one of the lines the agent returned in `{"lines":[...]}` is a labelled line of the task's fault.

These are development-only and report-only. They are not published results: the `nesso` binary is a nightly build, not a release on the fixed measurement machine, and nothing here feeds the scorecard. The CLI exposes no seed or temperature, so the same inputs give different sessions. This directory holds one repeat per model and arm, not a distribution.

**Inputs recorded in each report.** Nightly `nesso` 0.4.0+gfa9ff4f97592, Claude Code 2.1.330, default settings (`--max-turns` 12, `--session-timeout` 300). The dataset and query sha256 values are in `inputs` of each `report.json`.

| report | `--model` | resolved id | repeats | sessions |
| --- | --- | --- | ---: | ---: |
| `sonnet-nesso/`, `sonnet-nesso-overview/`, `sonnet-grep/` | `sonnet` | `claude-sonnet-5-5` | 1 | 28 per arm |
| `opus-nesso/`, `opus-nesso-overview/`, `opus-grep/` | `opus` | `claude-opus-5-5` | 1 | 28 per arm |

Thirty-seven of the 168 sessions stopped when the 5-hour usage limit was reached and were rerun later the same night, after it reset at 23:50 Europe/Rome on 3 December 2026. The other 131 sessions are from the first attempt. Each of those thirty-seven is still one fresh session; they are not continuations of the interrupted ones. The rerun covered the Sonnet grep arm's eight remaining BGL cause tasks, the Opus nesso arm's ten remaining BGL cause tasks, the Opus grep arm's eight remaining BGL cause tasks, and the Opus nesso-overview arm's eleven remaining tasks (one OpenTelemetry cause task and ten BGL cause tasks).

A "found" run is a run with `cited_hit`. Tokens are `input_total` (input plus cache creation and cache read). Paired wins count a nesso or nesso-overview run against the grep run of the same task: a found line beats a miss; if both found or both missed, fewer input tokens wins.

## Sonnet, 1 repeat

| arm | found | tool calls | input tokens incl. cache | output tokens | overview calls (sessions that started with it) | median input tokens | median tool calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| nesso | 28 of 28 | 89 | 1,349,140 | 25,002 | 5 (1) | 26,651 | 2.5 |
| nesso-overview | 26 of 28 | 101 | 1,596,344 | 26,004 | 28 (28) | 45,573.5 | 3 |
| grep | 24 of 28 | 193 | 1,327,336 | 29,264 | 0 | 44,409.5 | 6 |

Two Sonnet grep sessions (`hard-cause-06-bgl` and `hard-cause-17-bgl`) stopped on the turn budget after 13 calls, found nothing, and recorded no token count. They are counted as misses. The grep input-token total above therefore understates what those two sessions used. On the 26 tasks where both nesso and grep have a token count, nesso used 1,227,428 input tokens against grep's 1,327,336 (−7.5%). On the 24 tasks both found, nesso used 1,180,197 against 1,283,947 (−8.1%). nesso used 89 tool calls against 193 (−54%).

Paired, nesso against grep: 20 wins, 0 ties, 8 losses. On accuracy alone: nesso only in 4 sessions, grep only in 0, the same in 24. Paired, nesso-overview against grep: 16 wins, 0 ties, 12 losses. On accuracy alone: nesso-overview only in 3, grep only in 1, the same in 24.

Tasks where an arm missed the fault:

| task | nesso | nesso-overview | grep |
| --- | --- | --- | --- |
| hard-cause-06-bgl | found | found | miss (turn budget) |
| hard-cause-12-bgl | found | miss | found |
| hard-cause-13-bgl | found | miss | miss |
| hard-cause-14-bgl | found | found | miss |
| hard-cause-17-bgl | found | found | miss (turn budget) |

## Opus, 1 repeat

| arm | found | tool calls | input tokens incl. cache | output tokens | overview calls (sessions that started with it) | median input tokens | median tool calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| nesso | 28 of 28 | 87 | 1,150,556 | 33,196 | 4 (1) | 34,250 | 3 |
| nesso-overview | 27 of 28 | 96 | 2,089,492 | 34,181 | 28 (28) | 70,851 | 3 |
| grep | 26 of 28 | 137 | 2,101,319 | 37,346 | 0 | 51,216 | 5 |

nesso cited a fault line in all 28 sessions, grep in 26, nesso-overview in 27. nesso used 87 tool calls against grep's 137 (−36%) and 1,150,556 input tokens against 2,101,319 (−45%). On the 26 tasks both found, nesso used 1,103,021 against 1,878,479 (−41%). No session errored. Paired, nesso against grep: 19 wins, 0 ties, 9 losses. On accuracy alone: nesso only in 2 sessions, grep only in 0, the same in 26. Paired, nesso-overview against grep: 9 wins, 0 ties, 19 losses, mostly because the overview-first prompt used more tokens when both found the line. On accuracy alone: nesso-overview only in 1, grep only in 0, the same in 27.

Tasks where an arm missed the fault:

| task | nesso | nesso-overview | grep |
| --- | --- | --- | --- |
| hard-para-09-bgl | found | found | miss |
| hard-para-14-bgl | found | miss (a relevant line was returned, not cited) | miss |

## Sonnet with nesso against Opus with grep

The question these runs can start to answer is whether a cheaper model with nesso matches a stronger model with grep. On this hard set, Sonnet with nesso found the fault in all 28 tasks, used 89 tool calls and 1,349,140 input tokens; Opus with grep found it in 26 of 28, used 137 tool calls and 2,101,319 input tokens.

This is one repeat, not a distribution. A second repeat could miss a task that this one found, or the other way around.

## What the scripted floor does not show

The scripted runner on the same 28 tasks found a labelled line in 5 of 28 for nesso and in none for grep, because each arm made one call with the query's own words. Agents rephrase, so both arms find far more than that floor. The hard set still separates the arms on some BGL cause and paraphrase tasks, but it is not a set that grep mostly misses once a model is in the loop.

## Overview first

Left to choose, agents rarely call `overview` (5 of 28 Sonnet nesso sessions, 4 of 28 Opus nesso sessions; one session in each started with it). Telling them to call it first makes them do so in every session, and it does not help: the overview-first arm found two fewer tasks than plain nesso with Sonnet and one fewer with Opus, and it used more input tokens (about 18% more with Sonnet, about 82% more with Opus).

## Caveats

- One repeat is not a distribution.
- The queries were written by us after reading the relevant lines, to avoid their words. BGL relevance is the administrators' tag. There are 12 BGL categories and 3 OpenTelemetry faults, and related queries are not independent.
- Token counts include the CLI's system prompt and the tool descriptions, which differ between the arms, and cache tokens depend on what the service had cached.
- The two Sonnet grep sessions that hit the turn budget have no token count, so totals that include them understate grep's input tokens.
- The test split was not read.

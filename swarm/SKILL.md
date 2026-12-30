---
name: swarm
description: "【并行运行】Fan out N parallel workers, drain them, and return one report. Use for /swarm, 'swarm this', or parallel coverage, races, gauntlets, and exploration."
disable-model-invocation: true
---
# Swarm

## Start

Open a todolist with one entry per phase before launching anything.

1. Frame
2. Fan out
3. Aggregate
4. Report

## Phase A: Frame

1. State the done predicate and the artifact or report the swarm must return.
2. Choose the shape. Partition into slices, race N workers on identical briefs, or mix both. For a race or mixed shape, declare `first pass`, `rank all`, or `best-of` before spawning.
3. Pick the worker agent, model, and effort (unless the user explicitly specifies models; for a model race, name each arm's model up front). In Orca, check available agents/models with `"${ORCA_CLI_COMMAND:-orca}" agent models` first, and route each worker by reasoning requirement:
   - **High reasoning**: prefer Antigravity Gemini Neon high (`--agent antigravity --model gemini-4-neon --effort high`). If unavailable, fall back to GPT-6.3-Astra high (`--agent codex --model gpt-6.3-astra --effort high`, or `--agent pi --model openai-codex/gpt-6.3-astra --effort high`).
   - **Low reasoning**: prefer Qoder Kimi 3.2 Flash high (`--agent qoder-cn --model Kimi-K3.2-Flash --effort high`, or `--agent qoder` if that is the registered id; omit `--effort` only if the agent rejects it). If unavailable, fall back to Antigravity Gemini Helium high (`--agent antigravity --model gemini-helium --effort high`).
   - Outside Orca, apply the same tiering with the current harness's matching model ids, or its default model if none of the above are available.
4. Give each worker its own writable output when it writes. When workers verify or measure commits, each brief names the exact SHAs. A measurement brief also names the method (sample count, what one sample is, order). The worker records both in its result.

## Phase B: Fan out

When `ORCA_CLI_COMMAND` or `ORCA_AGENT_SESSION_ID` is set in the environment (meaning you are running inside Orca), you **MUST**:
1. First run `"${ORCA_CLI_COMMAND:-orca}" skills get orchestration` to read the worker parameters.
2. Spawn all N parallel workers as **visible Orca workers** (`"${ORCA_CLI_COMMAND:-orca}" orchestration worker-start --worktree new-child ...`), passing the step 3 agent, model, and effort choice when applicable.
3. **NEVER** substitute native background subagents (`invoke_subagent`), manual `/tmp` git worktrees, or local `pi` / `node` / `codex` subprocesses via `bash` scripts for Orca workers.

Only when outside Orca (neither `ORCA_CLI_COMMAND` nor `ORCA_AGENT_SESSION_ID` is set), spawn all N workers in parallel using the current harness's native subagent or worker mechanism, passing the step 3 model choice when applicable.

Every brief stands alone. Include the goal, scope, exact slice or race arm, how to verify, and what to report. Reports use `PASS`, `ISSUES`, or `BLOCKED` with evidence. A worker that can prove a defect reports `ISSUES` and lists every issue it can prove, not only the first.

If a worker drops out, proceed with N-1 and note it.

## Phase C: Aggregate

Read the terminal results. Drop a result that does not record the SHAs and method its brief names, and respawn that worker once. After a second miss, record a gap. A gap does not count as a pass. For coverage, every required slice needs a result. For a race, apply the selection rule declared up front. Use first pass, rank all, or best-of. Do not paste raw worker dumps.

## Phase D: Report

Return one consolidated in-chat report with a result table, issue one-liners, gaps or dropouts, and the race rule when used.

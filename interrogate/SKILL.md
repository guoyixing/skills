---
name: interrogate
description: "【盲区爆破】Use for \"interrogate\", \"adversarial review\", \"multi-model review\", \"challenge this\", \"stress test this code\", \"find blind spots\", or \"tear this apart\". Adversaries try to break a change or design, and only findings proven by a run survive."
disable-model-invocation: true
---

# Interrogate

Adversaries try to break a change or a design. A finding survives only when a run proves it. Report the findings. Do not apply fixes.

## Frame

The scope is what the user names. Otherwise it is the branch diff from its merge base with the base branch, through the working tree. State the intent with the **in-your-own-words** skill, from the user's message, the commits, and the PR description. Ask the user when the intent is unclear.

## Fan out

When `ORCA_CLI_COMMAND` or `ORCA_AGENT_SESSION_ID` is set in the environment (meaning you are running inside Orca), you **MUST**:
1. First run `"${ORCA_CLI_COMMAND:-orca}" skills get orchestration` to read the worker parameters.
2. Spawn 2 to 3 parallel adversaries as **visible Orca workers** (`"${ORCA_CLI_COMMAND:-orca}" orchestration worker-start --worktree new-child --agent pi --model openai-codex/gpt-6.3-astra --effort high ...`). Unless the user explicitly asks for other agents, models, or effort levels, **default every adversary worker to `--agent pi --model openai-codex/gpt-6.3-astra --effort high`**.
3. **NEVER** create manual `/tmp` git worktrees or spawn local `pi` / `node` / `codex` subprocesses via `bash` scripts as a substitute for Orca workers.

Only when outside Orca (neither `ORCA_CLI_COMMAND` nor `ORCA_AGENT_SESSION_ID` is set), spawn 2 to 3 parallel adversary subagents/workers using the current harness's native subagent mechanism or isolated worktrees/temp copies with uncommitted changes copied over.

Give each adversary the scope, the intent, and this brief:

> Break this change. Prove each finding with a run against the real code, such as a failing test, a repro script, or command output that shows the wrong behavior. For a design or plan, run a prototype or probe the current tree. Keep repros in your own worktree. Report each finding with a title, the exact command, the output it printed, and the output the intent requires. Leave out anything you did not run. That covers style, naming, structure, and risks that need a future change to matter. No findings is a valid result.

## Verify

Verify each finding yourself by rerunning its exact command against the current tree. Keep a finding only when the output reproduces the failure and the failure breaks the intent. Drop unverified or unreproducible findings, and merge findings that share a root cause. Keep every verified finding across all adversaries.

## Output

- **Intent**: the restatement.
- **Findings**: for each verified finding, the command, its output, how it breaks the intent, and the adversaries that found it. Say "no verified findings" when none survive.
- **Dropped**: for each adversary, the count of dropped findings and why.

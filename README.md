# Log Failure Detection

An original `nanoagent.plugin/v0001` task plugin for COMP 480/580, based on the supplied **NanoAgent production** plugin template and informed by the TA's **Weather Alert** plugin's pinned-reference + deterministic-verifier pattern. This is an independent repository: it does not import the other four tasks.

Determine the final status of every registered job from shuffled event logs. Inspect a sampled job's complete history, execute a proposed SQL rewrite, and repair it if its rows disagree with event replay.

The default example uses `{"batch":"edge"}`. The other supported batches are `retries` and `all-good`.

## Tools

| Contract tool | What it does | Input/output |
|---|---|---|
| `pin_log_truth` | Replay the ordered event stream before the agent begins and pin final states. | `contract.py` typed input and reference output |
| `read_job_logs` | Read registered jobs, unordered events, the sampled job ID, the classification rules and the proposed SQL. | Batch → records and query |
| `inspect_job_history` | Return every event for one registered job in ascending timestamp and sequence order. A registered job without events has an empty history. | Batch and job ID → history |
| `run_job_query` | Run a read-only SQLite query. Return every status row, the failed-job list derived from those rows and the saved report receipt. | Batch and SQL → statuses, failed IDs and receipt |
| `save_job_statuses` | Save a status for every registered job and exactly the set of failed/unfinished/missing jobs. | Typed candidate input and save output |

For `detect-failed-jobs`, inspect the sampled history, then run the proposed SQL. Check the result against the entire batch. Submit the `receipt` from a correct query run. The existing `save_job_statuses` tool also accepts computed statuses and failed IDs and returns a submission receipt.

## The latest-event query

Read-only SQL runs on the in-memory tables `jobs(job_id)` and `events(job_id, timestamp, sequence, event)`. The proposal computes `MAX(timestamp)` for each job and joins back to every event at that timestamp. The registry drives the outer join so jobs with no events remain visible. Submitted SQL returns the columns `job_id` and `status`.

| Batch | Sampled job | What the history shows |
|---|---|---|
| `edge` | `T` | At the final timestamp, sequence 7 is `ERROR` and sequence 8 is `SUCCESS`. The proposal returns both statuses. Replay yields one row, `succeeded`. Job `M` has no events and is `missing`. |
| `all-good` | `Y` | Two earlier events tie. A later `SUCCESS` has a lower sequence than the earlier `ERROR` and wins on timestamp. The proposal returns the correct single row. |
| `retries` | `A` | An error is followed by a restart and then success. The failed-job list excludes `A`. |

The failed-job list contains exactly the IDs with final status `running`, `failed` or `missing`. The verifier independently replays the pinned events in `(timestamp, sequence)` order, requires exactly one status row per registered job, and checks the ID list for omissions, additions and duplicates.

All tools use MCP over stdio and `NANOAGENT_WORKSPACE` supplied by NanoAgent. MCP tool schemas come from `slimconfig.output_schema()` of the classes in `contract.py`. Exceptions become tool errors, not successful results. The task has **no network access and requires no task-specific API key**.

## Layout

```text
.
├── nanoagent.yaml          # v0001 manifest: id, runtime, tools, task, permissions
├── contract.py             # typed input/output data classes; declarations only
├── .env                    # only comments/required environment-variable NAMES, never secrets
├── pyproject.toml          # independent uv project, Python 3.12+
├── uv.lock                 # pinned from supplied TA reference dependency graph
├── README.md / LICENSE / .gitignore
├── src/plugin/
│   ├── __main__.py         # MCP stdio server
│   ├── logic.py            # tools, reference and candidate creation
│   ├── datasets.py         # deterministic built-in task fixtures
│   └── storage.py          # bounded actual JSON report writer
├── verifier/
│   ├── __init__.py         # verify_input/output/task entry points
│   ├── rules.py            # independent deterministic outcome checks
│   └── checks.py           # safe saved-file, SHA-256 and verdict checks
├── tests/
│   ├── test_verifier.py    # positive, negative, missing, malformed, boundary cases
│   └── inputs/sample.json # sample task arguments
├── product/                # marketplace metadata and original SVG icon
└── ui/                     # default NanoAgent v0001 schema renderer
```

**Immutable report artifacts.** Both submission paths save content-addressed reports under `reports/result-<sha256>.json`. SQL reports include the query, its actual status rows with duplicates preserved, and the derived failed-job list.

**How verification works.** Independently replays the pinned events sorted by timestamp and sequence. Rejects missing/duplicated/unknown statuses and failed IDs, wrong retry classification, altered artifacts and mismatched reference data. The verifier imports only pure allowed Python modules, reads only the workspace report, never calls an LLM, and returns a `valid`, `score`, `message`, `details` verdict. The task score is 1.0 for a valid result, 0.0 otherwise.

## Develop and run

### Prerequisites

- Python **3.12 or newer**, Git, and [uv](https://docs.astral.sh/uv/getting-started/installation/). If you're on Windows, the course requires **WSL** for the RUSH Lab installer.
- Obtain the course [NanoAgent](https://github.com/RUSH-LAB/nanoagent) repository; its **production** snapshot is the basis of this plugin, using `spec: nanoagent.plugin/v0001`.
- Network access when installing dependencies. `uv` retrieves `slimconfig` from its upstream Git repository (declared in `[tool.uv.sources]`). This is a dependency fetch, **not** an API called by the task.

### Local setup and automated tests

From this plugin's folder:

```bash
uv sync --extra dev --frozen
uv run --extra dev --frozen pytest -v
```

The tests directly call the real tool implementation and the deterministic verifier, including tests that intentionally provide wrong results and alter/remove the saved file. No LLM or external API is required for tests. The test input file is `tests/inputs/sample.json`; edit it to choose other supported datasets.

### Inspect the plugin with NanoAgent

Install NanoAgent's development dependencies in its own project (the supplied `nanoagent-production/nanoagent` folder), then **from this plugin's folder**, use the NanoAgent executable from that project:

```bash
# One-time, from /path/to/nanoagent-production/nanoagent:
uv sync

# Back in THIS plugin folder:
uv run --project /path/to/nanoagent-production/nanoagent nanoagent plugin inspect .
```

If your nanoagent project checkout does not expose a `nanoagent` CLI or its spec differs, use the provided production snapshot and inspect compatibility before publishing. The framework checks exact names, typed contracts, product metadata and the deterministic verifier.

### Run an agent task locally with OpenRouter (optional)

The course RUSH Lab agent uses its configured **DeepSeek V4 Flash 0731** model and the TA-provided OpenRouter allowance; **you do not need an OpenRouter key to run the task's local pytest checks**. For a direct NanoAgent CLI agent run (outside RUSH), you do need a model credential and correct model ID:

1. Set `OPENROUTER_API_KEY` in **your terminal environment**, for example `export OPENROUTER_API_KEY=...` in WSL. Never commit a key in `.env`, source code, tests or a GitHub repository.
2. Copy `tests/agent_run.example.yaml` to a local config (or edit it in a private location) and replace the `model:` placeholder with the available **provider-qualified OpenRouter model ID**. The assignment names a model but does not provide a guaranteed API identifier.
3. Run the agent and inspect `result.json`, `verdict.json`, `reference.json`, `messages.json` and the `workspace/reports/result-<sha256>.json (use the exact path returned by the save tool)` artifact:

```bash
uv run --project /path/to/nanoagent-production/nanoagent nanoagent plugin agent \
  config=tests/agent_run.example.yaml home=/tmp/log-failure-detection-run
```

The example config assumes the current working directory is this plugin folder. For a second run, pick a new `home` directory. Its `max_steps` value permits reading, saving and submitting. The local model, pricing fields and limits are examples only; adjust to your actual account and the course instructions.

### Publish on RUSH Lab

1. Create **one separate GitHub repository for this folder**, push the contents including the lockfile and tests, and never include credentials.
2. Register the GitHub account with the TAs and confirm access at [rush-lab.org](https://rush-lab.org).
3. Use the installation command RUSH Lab presents (Windows users: run it inside WSL).
4. Publish the tested repository through the marketplace / `rush publish` workflow supplied by RUSH. If the platform rejects it, use NanoAgent's plugin inspection output to identify the precise packaging error and republish.
5. Run the task on RUSH; save **actual** arguments, run logs, output, verdict and validation/publishing logs for your PDF report.

### Reproducibility and limitations

- Task inputs are versioned JSON and all fixtures are code-defined and deterministic. No services or clock-dependent calls are required.
- Fixtures use fixed-width UTC timestamps and integer sequence numbers. Timestamps sort chronologically as text.
- Marketplace packaging checks alone do **not** prove verifier correctness. Use both the negative tests and actual hosted runs. Each RUSH run has its own workspace; a copied report from another workspace is not automatically trusted.

### Verification of multiple batches in one RUSH Lab session

Expected failed IDs are `B, C, E, F` in `retries`, `S, M` in `edge`, and an empty list in `all-good`. The submitted path and digest must match the receipt for the selected report.

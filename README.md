# DryRun Ops

A reversible customer operations workbench. Natural language creates a proposed batch, a separate role reviews its exact record set, and an atomic database transaction applies it. The demo includes 300 fictional companies.

[![Verify](https://github.com/munzahmed07/dryrun-ops/actions/workflows/check.yml/badge.svg)](https://github.com/munzahmed07/dryrun-ops/actions/workflows/check.yml)

**[Try the browser demo ↗](https://munzahmed07.github.io/dryrun-ops/)** · Preview and reverse changes on fictional accounts. The browser simulates both roles and resets on reload. No login required. Run the full application below for live model calls.

## Private cloud demo

[Open the Codespaces setup](https://codespaces.new/munzahmed07/dryrun-ops) or choose **Code → Codespaces → Create codespace on main**. Creating a codespace uses GitHub compute and storage. Check your remaining allowance first. Keep the forwarded port private. The dev container starts a SQLite demo with synthetic data and local rules. Open port **8202** in the Ports panel. Copy a role token from the workspace's generated .env file. Avoid sharing those credentials. Stop the codespace after use and delete it when you no longer need its stored data.

## Live model verification

Open **Actions → Verify → Run workflow** with the live Qwen3 option enabled. This uses a temporary runner with Docker Compose, PostgreSQL and Ollama. It downloads qwen3:1.7b in an isolated container. Routine pushes run the offline tests unless the head commit requests the model check. Each run removes its own disposable volumes. Actions usage counts against your GitHub plan.

For a local model stack with Docker, generate .env as described below and run the following commands from the repository root. Allow Ollama to start before pulling the model.

~~~sh
docker compose -f compose.yaml -f compose.qwen.yaml up -d ollama
docker compose -f compose.yaml -f compose.qwen.yaml exec ollama ollama pull qwen3:1.7b
docker compose -f compose.yaml -f compose.qwen.yaml up --build -d web
~~~

Open the app on localhost:8202. Stop this stack with `docker compose -f compose.yaml -f compose.qwen.yaml down`. The model and database volumes remain available. The smoke.py script is intended solely for the disposable CI environment.


![Operations desk](demo.png)

## Three-minute demo

Sign in as operator. Preview “Archive inactive customers.” Answer the follow-up with “12 months”. Inspect the eligible rows and model or rules trace. Switch to reviewer, open the approval queue, approve the batch and inspect the live directory. Roll back the same batch and compare versions. The saved table retains the preview version. The directory shows current values.

| Request | Effect after approval |
|---|---|
| Archive customers inactive for 12 months | Hide matching active accounts |
| Reactivate customers inactive for 18 months | Restore matching archived accounts |
| Flag customers inactive for 24 months | Mark matching active accounts for review |
| Categorize customers inactive for 36 months as VIP | Replace a category with standard, priority or VIP |

![Reviewer view](review.png)

## Design

~~~mermaid
flowchart TD
 A[Operator request] --> B{Duration present?}
 B -->|Missing| C[Save clarification]
 C -->|Reply| A
 B -->|Yes| D[Planner and policy checks]
 D --> E[Read-only MCP snapshot]
 E --> F[Risk and impact]
 F --> G[(Saved preview)]
 G --> H{Reviewer}
 H -->|Reject| I[Record rejection]
 H -->|Approve| J[Claim batch and verify versions]
 J --> K{All changes verified?}
 K -->|Yes| L[Commit changes and audit]
 K -->|No| M[Abort transaction]
 L --> N[Optional version-checked reversal]
~~~

- planner.py screens durations and proposes a typed Plan using a named function call when enabled. An independent language policy must recover the same operation, target and period. The rules option bypasses the model. Language support is deliberately bounded. Avoid unsupported qualifiers, geography, individual exclusions and compound operations. Always inspect the computed scope.
- main.py compiles interpretation, MCP preview and assessment into a LangGraph workflow. The MCP transport is in-process. The table directory_v2 holds customer fields and version. clarifications_v2 stores single-use follow-ups for 15 minutes. dryrun_runs_v2 stores a JSON checkpoint, status, ID and creation time. A new page load loses the current follow-up UI context. Saved previews survive restarts.
- Inactivity uses last purchase on or before the calendar cutoff, inclusive, with month-end clamping. Allowed duration is 1–60 months. More than 250 matches is rejected. No-op rows are excluded. An empty preview has no approval action.
- Risk is a deterministic heuristic. At least 100 changes is high. At least 25, or any nonempty archive or restoration, is medium unless already high. Other previews are low. All nonempty changes need review. The optional model summary receives counts and effects without individual row details and is advisory.
- The conditional status update, bound row writes, verification read and audit change commit together. Reversal requires the post-approval versions and restores the saved values while incrementing versions. Competing updates return 409. Refresh after network interruptions and check status before retrying. Newly matching customers are never added after preview.
- Raw text goes to the configured model in model mode. Synthetic accounts only. Role credentials are for a single local workspace. A database administrator can edit records. Audit history captures successful state changes, with no immutable external log. Draft and history retention require operational policy for a real service.

## API

| Route | Contract |
|---|---|
| GET /customers | Both roles can read the current directory |
| POST /plans | Operator submits {"text":"Flag customers inactive for 24 months","offline":true}. Omit offline to use the configured provider. |
| POST /plans with draft | Supply the returned draft ID and a text such as "12 months" |
| POST /runs/{id}/approve | Reviewer applies an unchanged snapshot within 24 hours |
| POST /runs/{id}/reject | Reviewer closes a pending batch |
| POST /runs/{id}/rollback | Reviewer reverses an unchanged applied batch |

## Standalone launch

Use Python 3.12 from the project directory. The combined Windows launcher is optional. These commands use PowerShell.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_keys.py
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8202
~~~

Skip setup_keys.py if .env already exists. It refuses to overwrite keys. On Linux or macOS use python3.12 and .venv/bin/python. Visit [dashboard](http://127.0.0.1:8202) or [interactive API](http://127.0.0.1:8202/docs). Use the matching token value. API clients send Authorization with Bearer followed by a space and the token. GET /health checks storage. GET /runs lists saved run summaries. GET /runs/{id} loads the full report. Missing credentials return 401, disallowed roles 403 and invalid requests typically 422.

## Environment and storage

| Setting | Standalone behavior |
|---|---|
| OPERATOR_TOKEN, REVIEWER_TOKEN | Distinct generated role credentials, each at least 24 characters |
| DATABASE_URL | Defaults to sqlite:///v2.db. Supports postgresql+psycopg://user:password@host:5432/database |
| POSTGRES_PASSWORD | Generated hexadecimal password for the local Compose database |
| MODEL | Empty uses rules. Set qwen3:1.7b for the local model |
| MODEL_BASE | For host Ollama use http://127.0.0.1:11434/v1 |
| MODEL_KEY | Optional bearer credential. Use ollama for a local placeholder |

The adapter requests a named function with JSON arguments. If a local Ollama response lacks a valid tool call, the app asks the same local model for a schema-constrained JSON reply. The same validation rules apply to both responses. External providers must support named function calls. The adapter retries a connection failure or timeout once, with a 100-second HTTP timeout per attempt. Remote endpoints may incur charges. Avoid sending private information. Only configure trusted providers. The bundle launcher overrides model and database settings for an isolated local demonstration. Run standalone to customize them.

## PostgreSQL with Compose

Generate .env first. Run docker compose up --build -d in this directory, then docker compose logs -f web. The web port binds to loopback. Stop with docker compose down to keep the database volume. Fresh Compose uses local rules. A container has its own loopback so a host Ollama address requires independent networking configuration. The provided Compose profile uses the local database administrator for convenience. Replace that account with a restricted service role before shared use.

## Tests and limitations

Run python -m pytest -q using the installed environment. Tests default to disposable SQLite. TEST_DATABASE_URL must only point to a dedicated disposable PostgreSQL database because tests modify rows. CI installs dependencies, runs tests and attempts a Compose health check. Browser clients keep tokens in memory. Both roles can read complete reports. Use synthetic data only. Roles are shared credentials, not individual identities. Before exposure to other users add identity management, encrypted transport, rate limits, migrations, retention limits and a separate audit store. This demo assumes a single worker and small histories.

See [interview notes](INTERVIEW.md) for design tradeoffs.

Set DEMO_SEED=0 before standalone startup to disable seeding an empty directory.

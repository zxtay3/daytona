# Veil — shared hackathon skeleton

Upload synthetic student data, plan an aggregate analysis without sending
records to a model, execute in Daytona, download filtered results, and delete
the workspace. **Qwen/Codex planning and Daytona execution are integrated.**
Configure a local Daytona key to run cloud analysis; Qwen is optional when the
local Codex CLI is authenticated. See PERSON3.md and docs/person-2-handoff.md.

## Start

Use Python 3.10+ for integration work (check SDK requirements).

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

The UI opens without API keys. Planning can use the authenticated local Codex
CLI; cloud execution requires DAYTONA_API_KEY in your ignored .env. Missing
credentials produce an explicit error, never simulated results. The tested
dependency versions are pinned in requirements.txt.

```sh
python3 -m unittest discover -v
```

## File ownership

| Person | Files | Next work |
|---|---|---|
| 1 — UI/integration | `app.py`, `requirements.txt`, `.env.example`, `.streamlit/config.toml`, README | Connect real modules, refine states, run full demo |
| 2 — Daytona | `sandbox_service.py`, `sandbox_worker.py` | Implement upload, fixed computation, suppression, deletion and cleanup |
| 3 — AI/data/tests (you) | `planner.py`, `sample_data.py`, `test_core.py` | Implement structured model planning and boundary tests |
| Shared/frozen | `contracts.py` | Coordinate any changes before editing |

Work in parallel against the existing contracts. Person 1 coordinates dependencies.
Integrate by minute 18, reserve the last 8 minutes for verification and rehearsal.

## Shared interfaces

- `make_plan(question: str) -> PlanResult`
- `make_sample_csv() -> bytes`
- `create_workspace(csv_bytes: bytes) -> str`
- `run_analysis(workspace_id: str, plan: dict) -> AnalysisResult`
- `delete_workspace(workspace_id: str) -> DeletionResult`

Exact result shapes and common validation are in `contracts.py`.
Creation/analysis failures raise sanitized `RuntimeError`; deletion failures
return `deleted=False`. Never log raw SDK exceptions containing data.

Input columns: `student_id,name,email,department,score,attendance`.
Mean permits score or attendance. Count requires metric=null. Grouping is always
department. No filters, individual lookups, arbitrary code, or extra plan keys.

The worker must reject missing/invalid values, omit groups smaller than five,
and return no suppressed labels/counts/values or reconstructive grand totals.
For count results, value=count. Upload `contracts.py` with the sandbox worker.

## Person 3 starting point

Implement the model call only in `planner.py`. Its input is a question, never
uploaded data. Serialize exact model messages for the UI, request structured
output with an explicit unsupported-request option, then call `validate_plan`.
Use an API timeout. Reject requests that cannot be expressed faithfully.
Set provider-specific variables in coordination with Person 1; the generic
MODEL variables are placeholders, not an existing provider configuration.

The sample generator is ready: 1,000 deterministic fictional records, including
one three-person department. Add mocked model tests proving that uploaded rows
cannot reach model messages, invalid output fails closed, and unsupported
requests are rejected. Add worker tests after Person 2 implements processing.

Known arithmetic fixture: a five-person department with scores 60,70,80,90,100
has mean 80; a separate three-person department must be absent from output.

## Privacy boundaries and demo acceptance

- Synthetic data only during development and the demo.
- Upload bytes pass through the app server in memory; no local processing of
  raw records beyond upload transport. Browser/Streamlit upload buffers may
  retain data during the session; sandbox deletion does not clear every copy.
- Model sees fixed schema and user question; users must not type personal
  records in their question. No uploaded records or raw errors in model calls.
- Only filtered aggregates leave the worker. Do not add raw-data previews.
- Suppression is a basic precaution, not a proof of anonymity. Production use
  needs output disclosure controls, authentication, retention review and
  protections against repeated-query inference.
- Person 2 must implement cleanup on failure and a provider-supported lifecycle
  backstop. Never mark a stopped or merely deletion-requested sandbox deleted.
- No claims of guaranteed erasure from provider backups or logs.

Before presenting: verify real upload → plan → execute → download → confirmed
delete, correct arithmetic, small-group suppression, identifier rejection,
and truthful failure states. Remove the skeleton banner only after integration.

## Integrated UI demo

1. Select Synthetic sample (or upload a synthetic CSV up to 10 MB).
2. Enter a question and click Generate plan.
3. Inspect What the AI receives and the proposed plan.
4. Click Run analysis; review and download the aggregate CSV.
5. Delete workspace and check confirmation. Failed cleanup retains a retry reference.

Changing datasets invalidates the old plan and clears old results. Delete any
active workspace before processing a different dataset. The approved schema is
imported from contracts.py and never includes identifier columns.

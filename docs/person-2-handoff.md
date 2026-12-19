# Veil — Person 2 handoff

Implemented in this repository:

- `sandbox_service.py`: create, execute, filtered-output validation, confirmed deletion, partial-failure recovery.
- `sandbox_worker.py`: strict CSV validation and fixed mean/count aggregation; suppress every group below five records.

The implementation changes are limited to those two files. This commit also includes component regression tests, a synthetic live-check script, and this handoff. Shared contracts, UI, planner, sample data, dependency files, and existing tests were not edited.

## Person 1: dependencies and environment

Add this exact verified dependency to `requirements.txt`:

```text
daytona[v0-sdk]==2.17.0
```

Keep the existing `python-dotenv>=1,<2` dependency. No pandas or third-party sandbox worker packages are needed. Daytona requires Python 3.10+; the local project `.venv` is Python 3.12.16 with Daytona 2.17.0 and python-dotenv 1.2.4 installed. Streamlit was not installed as part of this component's work.

Required configuration:

```dotenv
DAYTONA_API_KEY=<local secret>
# Optional; otherwise use the organization's configured default region:
DAYTONA_TARGET=
```

The supplied key is saved in the ignored local `.env` with owner-only permissions. No key is included in this handoff or sent to a sandbox. Rotate the key after the demo because it was shared in chat. The organization's default region was configured during testing.

Keep `DAYTONA_OTEL_ENABLED` and `DAYTONA_EXPERIMENTAL_OTEL_ENABLED` unset or false. The service refuses tracing-enabled configuration. SDK 2.x uses `Daytona().v0`; do not copy older root-client examples or assume `DAYTONA_API_URL` changes its routing. The mapping is documented in the [official Python SDK reference](https://www.daytona.io/docs/python-sdk/).

## Person 1: UI integration

Existing function names and result shapes are unchanged. `create_workspace()` and `run_analysis()` raise sanitized `RuntimeError` messages. `delete_workspace()` returns `deleted=False` for failed/unconfirmed deletion; retain the ID and offer retry.

Creation can fail before the UI receives its return value. `WorkspaceCreationError` subclasses `RuntimeError` and exposes `.workspace_id` when cleanup is unresolved. It may contain either the provider ID or a generated recovery name; both are accepted by `delete_workspace()`. The service also logs that reference alone, without records or SDK error details.

The current UI catches all exceptions and discards this recovery attribute. Person 1 should handle it before the broad exception branch, for example:

```python
from sandbox_service import WorkspaceCreationError

# Within the existing run try/except:
except WorkspaceCreationError as exc:
    s.workspace_id = exc.workspace_id
    s.deletion_message = {"deleted": False, "message": str(exc)}
    # The existing workspace section then offers deletion/retry when ID is set.
except RuntimeError as exc:
    st.error(str(exc))
    if s.workspace_id:
        cleanup()
```

Preserve an error message in session state if immediately rerunning Streamlit. A generated recovery name that is not found after an uncertain create deliberately reports unconfirmed deletion: an in-flight creation might still complete. Retain it for retry or dashboard recovery; do not clear it as confirmed deleted.

The planner remains outside this component's scope, so a complete UI → AI → sandbox demo has not been verified. The standalone service pipeline is verified against hardcoded plans and synthetic CSV bytes.

## Verified behavior

Live Daytona tests on 19 December 2026:

1. Created a sandbox, executed Python, deleted with `wait=True`, and independently received not-found on lookup.
2. Uploaded an eight-row synthetic CSV directly from memory. Five Engineering scores of 60, 70, 80, 90, 100 returned mean 80; attendance returned mean 90; count returned count/value 5.
3. The separate three-row department's label, count, and values were absent. `suppression_applied` was true.
4. Unsupported identifier metric was rejected.
5. A four-row-only dataset returned an empty `rows` list with suppression true.
6. A nonfinite score in a suppressed group caused generic rejection, including during a count operation.
7. Forced a client-side error after actual CSV upload; creation failure cleanup deleted the real sandbox and confirmed completion.
8. Repeated deletion requests succeeded safely.
9. The final worker processed Person 3's 1,000-row synthetic demo dataset for score mean, attendance mean, and count. All three matched an independent arithmetic oracle and returned only the four permitted departments. The small department was omitted.

All six test sandboxes were confirmed absent or destroyed through fresh provider lookups.

Local checks: 26 component regression tests, all 3 existing core tests, `git diff --check`, and `pip check` passed. After rebasing onto the team's planner changes, all 44 discovered tests passed. Regression coverage includes malformed CSV, duplicate/missing headers, empty departments, nonfinite values, oversized data, both numeric metrics, extreme finite means, threshold boundaries, unsafe plans, output shape validation, deletion failures, timeouts, and partial-creation recovery.

Run the supplied regression file from the repository root:

```sh
.venv/bin/python -B -m unittest -v test_sandbox_pipeline
```

The supplied `scripts/live_sandbox_checks.py` creates temporary cloud resources and deletes them; it requires the local credential. It tests all-suppressed output, malformed input, and partial-setup cleanup.

## Data handling and lifecycle

- App-server upload handling uses bytes in memory; no production upload is saved locally.
- Fixed remote CSV path: `/tmp/veil/students.csv`, in a mode-0700 directory.
- Fixed worker command; plan JSON is supplied through the SDK's environment dictionary, not shell interpolation.
- The worker validates the plan independently and validates all rows before returning anything.
- Only allowed department aggregates leave the worker. No totals, raw rows, identifiers, or execution logs are returned to the UI.
- Sandboxes are private, have outbound networking blocked, and receive no model credentials or attached volumes. This component never creates data snapshots.
- Lifecycle settings: five-minute inactivity stop, immediate deletion when stopped, and a 30-minute wall-clock TTL. These settings were accepted and reported by the live provider. Their semantics are verified against the installed SDK and [official lifecycle parameter documentation](https://www.daytona.io/docs/python-sdk/sync/daytona/).
- Explicit cleanup uses `delete(wait=True)` plus a fresh lookup. A stopped sandbox or accepted deletion request is not counted as deletion. See [official deletion semantics](https://www.daytona.io/docs/en/python-sdk/sync/sandbox/).

Small-group suppression is a basic disclosure precaution, not guaranteed anonymization. Confirmed provider resource deletion does not establish physical erasure from provider backups, nor clear browser memory or previously downloaded reports.

## Backend review fixes

The worker now enforces one row per student: `student_id` is trimmed, must be
nonempty, and must be unique across the entire file (including suppressed groups).
IDs remain case-sensitive. Duplicate records are rejected rather than silently
removed, so counts and the five-person threshold refer to distinct declared IDs.
This does not establish that the supplied IDs correspond to real unique people.

Department labels are restricted to the fixed public categories in `contracts.py`:
Engineering, Business, Science, Arts, and Small department. Matching ignores case
and surrounding whitespace; output always uses the canonical spelling. Unknown
labels, personal information, and formula-like labels are rejected, including in
suppressed groups. New categories require an explicit reviewed policy change.
The service independently rejects aggregate output with non-approved labels.

CSV field parsing now permits fields up to the existing 10 MB total-file bound,
so long notes in unused columns no longer trip Python's default 128 KiB field
limit. The original parser limit is restored after execution. Oversized files,
duplicate IDs, and unknown departments have fixed, actionable validation messages.
The worker and service forward only allowlisted messages, never raw input/errors.

Qwen response envelopes are type-checked before accessing nested fields. Malformed
provider responses become sanitized provider failures and use Codex in auto mode;
unsupported or invalid analysis plans still do not trigger provider fallback.

Regression checks:

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python scripts/live_backend_regressions.py
```

The second command uses synthetic data in a real sandbox and confirms deletion.
No frontend changes are needed; function signatures and result shapes are unchanged.

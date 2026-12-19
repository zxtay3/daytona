"""Veil's Daytona boundary; verified with daytona[v0-sdk]==2.17.0.

Person 1: install that pinned dependency and provide DAYTONA_API_KEY. Optional
DAYTONA_TARGET selects a region; otherwise configure the organization's default.
On creation failure, retain exc.workspace_id when present for a cleanup retry.
Only source files are read locally: uploads remain bytes until sent to Daytona.
"""
from contextlib import contextmanager
import json
import logging
import math
import os
from pathlib import Path
import re
import uuid

from contracts import AnalysisResult, DeletionResult, MAX_UPLOAD_BYTES, MIN_GROUP_SIZE, validate_plan, APPROVED_DEPARTMENTS, CSV_VALIDATION_ERRORS

REMOTE_DIR = "/tmp/veil"
CSV_PATH = REMOTE_DIR + "/students.csv"
WORKER_COMMAND = "python3 -B -E -s /tmp/veil/sandbox_worker.py 2>/dev/null"
REQUEST_TIMEOUT = 15
EXECUTION_TIMEOUT = 30
LIFECYCLE_TIMEOUT = 45
UPLOAD_TIMEOUT = 30
_LOGGER = logging.getLogger(__name__)


class WorkspaceCreationError(RuntimeError):
    """Sanitized creation error retaining a provider ID/name for recovery."""

    def __init__(self, message: str, workspace_id: str = None):
        super().__init__(message)
        self.workspace_id = workspace_id


@contextmanager
def _client():
    root = None
    try:
        from dotenv import load_dotenv
        from daytona import Daytona, DaytonaConfig
        load_dotenv(Path(__file__).with_name(".env"))
        if not os.environ.get("DAYTONA_API_KEY", "").strip():
            raise RuntimeError()
        # The installed v0 SDK allows these env flags to override config=False.
        if any(os.environ.get(key, "").lower() == "true" for key in
               ("DAYTONA_OTEL_ENABLED", "DAYTONA_EXPERIMENTAL_OTEL_ENABLED")):
            raise RuntimeError()
        root = Daytona(DaytonaConfig(otel_enabled=False))
        client = root.v0
    except Exception:
        if root is not None:
            try:
                root.close()
            except Exception:
                pass
        raise RuntimeError(
            "Daytona is unavailable. Check the SDK, API key, and disabled SDK tracing."
        ) from None
    try:
        yield client
    finally:
        try:
            root.close()
        except Exception:
            pass


def _valid_reference(value) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(
        r"(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|veil-[0-9a-f]{32})", value
    ))


def _destroyed(sandbox) -> bool:
    state = sandbox.state
    return getattr(state, "value", state) == "destroyed"


def _delete(client, workspace_id: str) -> DeletionResult:
    from daytona.v0 import DaytonaNotFoundError
    success = {"deleted": True, "message": "Workspace deletion confirmed"}
    failure = {"deleted": False,
               "message": "Workspace deletion could not be confirmed. Keep the workspace ID and retry cleanup."}
    try:
        sandbox = client.get(workspace_id, request_timeout=REQUEST_TIMEOUT)
    except DaytonaNotFoundError:
        # A recovery name may represent a create whose response was lost. An
        # early 404 cannot prove that request will not eventually complete.
        return failure if workspace_id.startswith("veil-") else success
    except Exception:
        return failure
    if _destroyed(sandbox):
        return success
    try:
        # Default wait=False only acknowledges the request. Never use it here.
        sandbox.delete(timeout=LIFECYCLE_TIMEOUT, wait=True)
    except Exception:
        # A timed-out delete may nevertheless finish: verify actual state below.
        pass
    try:
        observed = client.get(workspace_id, request_timeout=REQUEST_TIMEOUT)
        return success if _destroyed(observed) else failure
    except DaytonaNotFoundError:
        return success
    except Exception:
        return failure


def create_workspace(csv_bytes: bytes) -> str:
    """Create an ephemeral sandbox and upload bytes directly from memory."""
    if not isinstance(csv_bytes, bytes) or not csv_bytes or len(csv_bytes) > MAX_UPLOAD_BYTES:
        raise RuntimeError("Upload must be nonempty and at most 10 MB.")
    try:
        from daytona.v0 import CreateSandboxFromSnapshotParams, DaytonaNotFoundError
        source_dir = Path(__file__).resolve().parent
        sources = [(name, (source_dir / name).read_bytes())
                   for name in ("sandbox_worker.py", "contracts.py")]
    except Exception:
        raise RuntimeError("Workspace setup is unavailable. Check the Daytona SDK and worker installation.") from None

    # Known before the request: lets us recover even if create's response is lost.
    recovery_reference = "veil-" + uuid.uuid4().hex
    with _client() as client:
        sandbox = None
        try:
            params = CreateSandboxFromSnapshotParams(
                name=recovery_reference, language="python", public=False,
                env_vars={}, volumes=[], network_block_all=True,
                labels={"app": "veil", "purpose": "aggregate-analysis"},
                target=os.environ.get("DAYTONA_TARGET") or None,
                # Verified SDK semantics: minutes idle -> stop; 0 -> delete on
                # stop; TTL -> destroy after wall-clock lifetime in any state.
                auto_stop_interval=5, auto_delete_interval=0, ttl_minutes=30,
            )
            sandbox = client.create(params, timeout=LIFECYCLE_TIMEOUT)
            if not _valid_reference(sandbox.id):
                raise RuntimeError()
            recovery_reference = sandbox.id
            setup = sandbox.process.exec("mkdir -m 700 /tmp/veil", timeout=REQUEST_TIMEOUT)
            if setup.exit_code != 0:
                raise RuntimeError()
            for name, source in sources:
                sandbox.fs.upload_file(source, REMOTE_DIR + "/" + name, timeout=UPLOAD_TIMEOUT)
            sandbox.fs.upload_file(csv_bytes, CSV_PATH, timeout=UPLOAD_TIMEOUT)
            return sandbox.id
        except Exception as exc:
            reported_id = getattr(exc, "sandbox_id", None)
            if _valid_reference(reported_id):
                recovery_reference = reported_id
            # Recover creation failures (including a lost response) by the unique
            # name as well as IDs. Do not mistake an early 404 for proof that an
            # in-flight create can never finish.
            found = sandbox is not None
            if not found:
                try:
                    recovered = client.get(recovery_reference, request_timeout=REQUEST_TIMEOUT)
                    recovery_reference = recovered.id
                    found = True
                except DaytonaNotFoundError:
                    pass
                except Exception:
                    pass
            if found and _delete(client, recovery_reference)["deleted"]:
                raise WorkspaceCreationError("Workspace setup failed. The temporary workspace was deleted.") from None
            # Only a generated name/provider ID is logged, never the SDK error.
            _LOGGER.warning("Veil cleanup unconfirmed; recovery reference: %s", recovery_reference)
            raise WorkspaceCreationError(
                "Workspace setup failed and cleanup could not be confirmed. "
                "Retry deletion using recovery reference: " + recovery_reference,
                workspace_id=recovery_reference,
            ) from None


def _filtered_result(payload: str, plan: dict) -> AnalysisResult:
    """Fail closed if worker output ever violates the aggregate-only contract."""
    if not isinstance(payload, str) or len(payload) > MAX_UPLOAD_BYTES:
        raise ValueError()
    result = json.loads(payload)
    if not isinstance(result, dict) or set(result) != {"rows", "operation", "metric", "suppression_applied"}:
        raise ValueError()
    if result["operation"] != plan["operation"] or result["metric"] != plan["metric"]:
        raise ValueError()
    if type(result["suppression_applied"]) is not bool or not isinstance(result["rows"], list):
        raise ValueError()
    seen = set()
    for row in result["rows"]:
        if not isinstance(row, dict) or set(row) != {"department", "count", "value"}:
            raise ValueError()
        department, count, value = row["department"], row["count"], row["value"]
        if not isinstance(department, str) or department not in APPROVED_DEPARTMENTS or department in seen:
            raise ValueError()
        seen.add(department)
        if type(count) is not int or count < MIN_GROUP_SIZE:
            raise ValueError()
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError()
        if plan["operation"] == "count" and (type(value) is not int or value != count):
            raise ValueError()
    return result


class DatasetValidationError(RuntimeError):
    """Allowlisted worker validation error safe to show to the caller."""


def run_analysis(workspace_id: str, plan: dict) -> AnalysisResult:
    """Execute fixed Python with the validated plan passed as JSON env data."""
    try:
        approved = validate_plan(plan)
    except Exception:
        raise RuntimeError("Analysis plan is not supported.") from None
    if not _valid_reference(workspace_id):
        raise RuntimeError("Workspace is unavailable. Create a new workspace.")
    try:
        with _client() as client:
            sandbox = client.get(workspace_id, request_timeout=REQUEST_TIMEOUT)
            response = sandbox.process.exec(
                WORKER_COMMAND,
                env={"VEIL_PLAN_JSON": json.dumps(approved, allow_nan=False)},
                timeout=EXECUTION_TIMEOUT,
            )
            if response.exit_code != 0:
                # Never forward arbitrary worker output or raw execution errors.
                if isinstance(response.result, str) and len(response.result) < 1024:
                    failure = json.loads(response.result)
                    if (isinstance(failure, dict) and set(failure) == {"error"}
                            and failure["error"] in CSV_VALIDATION_ERRORS):
                        raise DatasetValidationError(failure["error"])
                raise ValueError()
            return _filtered_result(response.result, approved)
    except DatasetValidationError:
        raise
    except Exception:
        raise RuntimeError(
            "Analysis could not be completed. Check the CSV format and required values, "
            "or retry with a new workspace."
        ) from None


def delete_workspace(workspace_id: str) -> DeletionResult:
    """Delete, then confirm destroyed/absent; repeated requests are safe."""
    if not _valid_reference(workspace_id):
        return {"deleted": False, "message": "Workspace deletion could not be confirmed: invalid workspace ID."}
    try:
        with _client() as client:
            return _delete(client, workspace_id)
    except Exception:
        return {"deleted": False,
                "message": "Workspace deletion could not be confirmed. Check Daytona access and retry cleanup."}

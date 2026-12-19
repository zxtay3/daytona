"""PERSON 2: Real Daytona integration belongs here; never simulate success."""
from contracts import AnalysisResult, DeletionResult, MAX_UPLOAD_BYTES, validate_plan


def create_workspace(csv_bytes: bytes) -> str:
    """Create sandbox, upload from memory, return ID.

    TODO: validate installed SDK; configure lifecycle cleanup; clean up
    partial failures. Preserve failed-cleanup IDs for operator recovery.
    No local upload files, raw logs, model keys, snapshots, or volumes.
    """
    if not csv_bytes or len(csv_bytes) > MAX_UPLOAD_BYTES:
        raise RuntimeError("Upload must be nonempty and at most 10 MB.")
    raise RuntimeError("Daytona workspace creation is not implemented yet (Person 2).")


def run_analysis(workspace_id: str, plan: dict) -> AnalysisResult:
    """Run fixed worker in Daytona. Pass JSON as data, never shell code.

    TODO: independently validate plan; bound execution time; return only
    filtered aggregates. Upload contracts.py alongside sandbox_worker.py.
    Sanitize errors before they leave this module.
    """
    try:
        validate_plan(plan)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from None
    raise RuntimeError("Daytona analysis is not implemented yet (Person 2).")


def delete_workspace(workspace_id: str) -> DeletionResult:
    """TODO: idempotent actual deletion, waiting for confirmed completion."""
    return {"deleted": False, "message": "Deletion is not implemented yet (Person 2)."}

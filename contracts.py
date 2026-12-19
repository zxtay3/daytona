"""Shared contract. Coordinate changes with all three teammates."""
from typing import Any, Dict, List, Optional, TypedDict

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MIN_GROUP_SIZE = 5
# Fixed public labels: arbitrary uploaded text must never become output labels.
APPROVED_DEPARTMENTS = ("Engineering", "Business", "Science", "Arts", "Small department")
DATA_ERROR = "CSV is malformed or contains missing or invalid required values."
DEPARTMENT_ERROR = "Department must be one of: Engineering, Business, Science, Arts, Small department."
STUDENT_ID_ERROR = "Each student_id must be nonempty and unique; provide one row per student."
CSV_SIZE_ERROR = "CSV must be nonempty and at most 10 MB."
CSV_VALIDATION_ERRORS = (DATA_ERROR, DEPARTMENT_ERROR, STUDENT_ID_ERROR, CSV_SIZE_ERROR)
CSV_COLUMNS = ("student_id", "name", "email", "department", "score", "attendance")
APPROVED_SCHEMA = {"department": "category", "score": "number", "attendance": "number"}


class AnalysisPlan(TypedDict):
    operation: str
    metric: Optional[str]
    group_by: str


class PlanResult(TypedDict):
    ok: bool
    plan: Optional[AnalysisPlan]
    model_input: str
    error: Optional[str]


class AggregateRow(TypedDict):
    department: str
    count: int
    value: float


class AnalysisResult(TypedDict):
    rows: List[AggregateRow]
    operation: str
    metric: Optional[str]
    suppression_applied: bool


class DeletionResult(TypedDict):
    deleted: bool
    message: str


def validate_plan(plan: Any) -> AnalysisPlan:
    """Reject unknown fields and unsupported operations at both boundaries."""
    if not isinstance(plan, dict) or set(plan) != {"operation", "metric", "group_by"}:
        raise ValueError("Plan must contain only operation, metric, and group_by.")
    if plan["group_by"] != "department":
        raise ValueError("Only department grouping is supported.")
    if plan["operation"] == "mean":
        if plan["metric"] not in ("score", "attendance"):
            raise ValueError("Mean requires score or attendance.")
    elif plan["operation"] == "count":
        if plan["metric"] is not None:
            raise ValueError("Count requires a null metric.")
    else:
        raise ValueError("Only mean and count are supported.")
    return dict(plan)

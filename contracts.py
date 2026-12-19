"""Shared contract. Coordinate changes with all three teammates."""
from typing import Any, Dict, List, Optional, TypedDict

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MIN_GROUP_SIZE = 5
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

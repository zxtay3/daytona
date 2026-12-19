"""PERSON 2: This module must execute INSIDE Daytona, not the app server."""
from contracts import AnalysisResult, validate_plan


def analyze_csv(csv_path: str, plan: dict) -> AnalysisResult:
    """TODO: validate CSV then aggregate with a fixed processing routine.

    Require all CSV_COLUMNS, nonempty departments, and finite numeric
    score/attendance. Reject malformed input without leaking cell values.
    Suppress departments with fewer than MIN_GROUP_SIZE records; omit their
    names, counts and values. No grand totals. For count, value=count.
    Return only the AnalysisResult contract. Never emit raw rows or errors.
    """
    validate_plan(plan)
    raise NotImplementedError("Sandbox worker is not implemented yet (Person 2).")

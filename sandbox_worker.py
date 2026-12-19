"""Fixed, standard-library-only aggregate worker executed inside Daytona.

Only the CLI's filtered JSON result crosses the execution boundary. Never print
input, exception details, or intermediate aggregates here.
"""
import csv
import io
import json
import math
import os
from statistics import mean
import sys

from contracts import (
    AnalysisResult, CSV_COLUMNS, MAX_UPLOAD_BYTES, MIN_GROUP_SIZE, validate_plan,
)

CSV_PATH = "/tmp/veil/students.csv"
DATA_ERROR = "CSV is malformed or contains missing or invalid required values."


def analyze_csv(csv_path: str, plan: dict) -> AnalysisResult:
    """Validate all records before releasing any department aggregates."""
    try:
        approved = validate_plan(plan)
    except Exception:
        raise RuntimeError("Analysis plan is not supported.") from None

    try:
        with open(csv_path, "rb") as source:
            content = source.read(MAX_UPLOAD_BYTES + 1)
        if not content or len(content) > MAX_UPLOAD_BYTES or b"\x00" in content:
            raise ValueError()
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader)
        if len(header) != len(set(header)) or not set(CSV_COLUMNS).issubset(header):
            raise ValueError()
        indices = {column: header.index(column) for column in CSV_COLUMNS}
        groups = {}
        for row in reader:
            if len(row) != len(header):
                raise ValueError()
            department = row[indices["department"]].strip()
            if not department:
                raise ValueError()
            numbers = {}
            for column in ("score", "attendance"):
                number = float(row[indices[column]])
                if not math.isfinite(number):
                    raise ValueError()
                numbers[column] = number
            group = groups.setdefault(department, {"count": 0, "values": []})
            group["count"] += 1
            if approved["operation"] == "mean":
                group["values"].append(numbers[approved["metric"]])
        if not groups:
            raise ValueError()

        rows = []
        suppressed = False
        for department, group in sorted(groups.items()):
            count = group["count"]
            if count < MIN_GROUP_SIZE:
                suppressed = True
                continue
            # statistics.mean uses exact intermediate sums, avoiding overflow
            # and underflow for finite values near the float limits.
            value = (mean(group["values"])
                     if approved["operation"] == "mean" else count)
            if not math.isfinite(value):
                raise ValueError()
            rows.append({"department": department, "count": count, "value": value})
        return {"rows": rows, "operation": approved["operation"],
                "metric": approved["metric"], "suppression_applied": suppressed}
    except Exception:
        raise RuntimeError(DATA_ERROR) from None


def main() -> int:
    """Read the plan as JSON data, never executable source or shell text."""
    try:
        plan_json = os.environ.get("VEIL_PLAN_JSON", "")
        if len(plan_json) > 1024:
            raise ValueError()
        result = analyze_csv(CSV_PATH, json.loads(plan_json))
        payload = json.dumps(result, allow_nan=False, separators=(",", ":"))
    except Exception:
        # A fixed marker and nonzero status; no raw exceptions on either stream.
        sys.stdout.write('{"error":"Analysis rejected invalid input."}\n')
        return 1
    sys.stdout.write(payload + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

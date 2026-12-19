"""Veil: temporary analysis of synthetic sensitive-looking datasets."""
import hashlib
import json

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from pathlib import Path

from contracts import APPROVED_SCHEMA, MAX_UPLOAD_BYTES

from planner import make_plan
from sample_data import make_sample_csv
from sandbox_service import WorkspaceCreationError, create_workspace, run_analysis, delete_workspace

load_dotenv(Path(__file__).with_name(".env"))
MAX_BYTES = MAX_UPLOAD_BYTES

st.set_page_config(page_title="Veil", page_icon="🔒", layout="centered")
st.title("Veil")
st.caption("Temporary sandboxed analysis of synthetic student records")
st.warning("Small groups are suppressed. This is not a guarantee of anonymity.")

DEFAULTS = {
    "workspace_id": None,
    "workspace_source": None,
    "deletion_status": "Not created",
    "deletion_message": "No active workspace",
    "plan_response": None,
    "plan_question": None,
    "plan_source": None,
    "results": None,
    "results_source": None,
    "busy": False,
    "question_seen": "",
    "source_seen": None,
    "processing_error": None,
}
for key, default in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = default


def attempt_delete():
    """Never mark deletion successful without an affirmative service result."""
    wid = st.session_state.workspace_id
    if not wid:
        return
    st.session_state.deletion_status = "Deleting"
    st.session_state.deletion_message = "Deletion requested"
    try:
        response = delete_workspace(wid)
        if isinstance(response, dict) and response.get("deleted") is True:
            st.session_state.workspace_id = None
            st.session_state.workspace_source = None
            st.session_state.deletion_status = "Deleted"
            st.session_state.deletion_message = str(response.get("message") or "Workspace deletion confirmed")
        else:
            st.session_state.deletion_status = "Deletion failed"
            st.session_state.deletion_message = str(response.get("message") or "Deletion was not confirmed") if isinstance(response, dict) else "Deletion was not confirmed"
    except Exception:
        st.session_state.deletion_status = "Deletion failed"
        st.session_state.deletion_message = "Deletion could not be confirmed. Retry or contact an organizer."


st.subheader("1. Choose data")
mode = st.radio("Dataset source", ["Synthetic sample", "Upload CSV"], horizontal=True)
file = st.file_uploader("CSV (maximum 10 MB)", type=["csv"], accept_multiple_files=False) if mode == "Upload CSV" else None

csv_bytes = None
filename = "synthetic_students.csv" if mode == "Synthetic sample" else (file.name if file else None)
source_id = None
file_error = None
if mode == "Synthetic sample":
    try:
        csv_bytes = make_sample_csv()
    except Exception:
        file_error = "Sample data could not be loaded."
elif file is not None:
    if file.size > MAX_BYTES:
        file_error = "CSV exceeds the 10 MB limit."
    else:
        csv_bytes = file.getvalue()  # In memory only; never written or cached.

if csv_bytes is not None:
    if not isinstance(csv_bytes, bytes):
        file_error = "Dataset must be CSV bytes."
    elif len(csv_bytes) > MAX_BYTES:
        file_error = "CSV exceeds the 10 MB limit."
    else:
        source_id = hashlib.sha256(csv_bytes).hexdigest()

if file_error:
    st.error(file_error)
if filename:
    st.write("**Filename:**", filename)
st.write("**Approved schema (the only schema supplied to the planner):**")
st.code(json.dumps(APPROVED_SCHEMA, indent=2), language="json")
st.caption("Raw records are never previewed or sent to the planner by this interface.")

# A changed upload or mode must never silently reuse an existing workspace.
if source_id != st.session_state.source_seen:
    st.session_state.source_seen = source_id
    st.session_state.plan_response = None
    st.session_state.plan_question = None
    st.session_state.plan_source = None
    st.session_state.results = None
    st.session_state.results_source = None
    st.session_state.processing_error = None

active = st.session_state.workspace_id is not None
source_changed = active and source_id != st.session_state.workspace_source
if source_changed:
    st.error("Dataset changed. Delete the existing workspace before running another dataset.")

st.subheader("2. Ask and preview")
question = st.text_input("Question — do not include personal details", placeholder="What is the average score by department?")
st.caption("Examples: Average attendance by department · How many students are in each department?")
if question != st.session_state.question_seen:
    st.session_state.question_seen = question
    st.session_state.plan_response = None
    st.session_state.plan_question = None
    st.session_state.plan_source = None

can_plan = bool(question.strip() and source_id and not source_changed and not st.session_state.busy)
if st.button("Generate plan", disabled=not can_plan):
    st.session_state.busy = True
    try:
        with st.spinner("Planning your analysis…"):
            response = make_plan(question.strip())
        if not isinstance(response, dict):
            raise ValueError("Invalid planner response")
        st.session_state.plan_response = response
        st.session_state.plan_question = question
        st.session_state.plan_source = source_id
    except Exception:
        st.session_state.plan_response = {"ok": False, "plan": None, "model_input": "", "error": "Unable to generate a plan. Please try again."}
    finally:
        st.session_state.busy = False

response = st.session_state.plan_response
valid_plan = bool(response and response.get("ok") is True and isinstance(response.get("plan"), dict)
                  and st.session_state.plan_question == question and st.session_state.plan_source == source_id)
if response:
    with st.expander("What the AI receives", expanded=False):
        st.code(str(response.get("model_input") or "No model request was sent."), language="text")
    if valid_plan:
        st.write("**Proposed analysis plan**")
        st.json(response["plan"])
    else:
        st.error(str(response.get("error") or "The question could not be planned."))

st.subheader("3. Run in Daytona")
if active:
    st.info("An active workspace already exists. Reuse it for the same dataset, or delete it before changing datasets.")

can_run = valid_plan and not source_changed and not st.session_state.busy and bool(csv_bytes)
if st.button("Run analysis", disabled=not can_run):
    st.session_state.busy = True
    st.session_state.results = None
    st.session_state.processing_error = None
    try:
        if st.session_state.workspace_id is None:
            wid = create_workspace(csv_bytes)
            if not isinstance(wid, str) or not wid:
                raise RuntimeError("Workspace creation was not confirmed.")
            st.session_state.workspace_id = wid
            st.session_state.workspace_source = source_id
            st.session_state.deletion_status = "Active"
            st.session_state.deletion_message = "Workspace active"
        output = run_analysis(st.session_state.workspace_id, response["plan"])
        if not isinstance(output, dict) or not isinstance(output.get("rows"), list):
            raise RuntimeError("Analysis did not return a valid aggregate result.")
        st.session_state.results = output
        st.session_state.results_source = source_id
    except WorkspaceCreationError as exc:
        st.session_state.workspace_id = exc.workspace_id
        st.session_state.workspace_source = source_id if exc.workspace_id else None
        st.session_state.processing_error = str(exc)
        st.session_state.deletion_status = "Deletion failed" if exc.workspace_id else "No active workspace"
        st.session_state.deletion_message = "Setup cleanup is unconfirmed. Retry deletion." if exc.workspace_id else str(exc)
    except RuntimeError as exc:
        st.session_state.processing_error = str(exc)
        if st.session_state.workspace_id:
            attempt_delete()
    except Exception:
        st.session_state.processing_error = "Processing failed. Please retry or contact an organizer."
        if st.session_state.workspace_id:
            attempt_delete()
    finally:
        st.session_state.busy = False

if st.session_state.processing_error:
    st.error(st.session_state.processing_error)

if st.session_state.results is not None:
    st.subheader("4. Aggregate results")
    result = st.session_state.results
    st.caption(f"Operation: {result.get('operation', 'unknown')} | Metric: {result.get('metric', 'unknown')}")
    if result.get("suppression_applied") is True:
        st.info("Small-group suppression applied by the analysis worker.")
    else:
        st.caption("No groups were below the suppression threshold.")
    # Only the aggregate rows returned by the service are shown, never uploaded records.
    rows = result["rows"]
    aggregate_df = pd.DataFrame(rows, columns=["department", "count", "value"])
    st.dataframe(aggregate_df, hide_index=True, use_container_width=True)
    st.download_button("Download aggregate CSV", data=aggregate_df.to_csv(index=False).encode("utf-8"),
                       file_name="veil_aggregate.csv", mime="text/csv")

st.subheader("5. Delete workspace")
status = st.session_state.deletion_status
st.write(f"**Status:** {status}")
st.caption(st.session_state.deletion_message)
if st.session_state.workspace_id is not None:
    label = "Retry deletion" if status == "Deletion failed" else "Delete workspace"
    if st.button(label, disabled=st.session_state.busy):
        st.session_state.busy = True
        try:
            attempt_delete()
        finally:
            st.session_state.busy = False
        st.rerun()
else:
    st.caption("Aggregate results remain downloadable after workspace deletion.")

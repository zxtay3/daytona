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

st.set_page_config(page_title="Veil", page_icon="◈", layout="wide")
st.markdown("""
<style>
  .stApp {background: radial-gradient(ellipse at 90% 0%, #123132 0%, #0b1018 43%);}
  .block-container {max-width: 1480px; padding: 2.2rem 2.4rem 1rem;}
  header[data-testid="stHeader"] {background: transparent;}
  [data-testid="stVerticalBlock"] {gap: .65rem;}
  [data-testid="stVerticalBlockBorderWrapper"] > div {border-color: #273340 !important; border-radius: 16px !important; background: #111923;}
  h1, h2, h3 {letter-spacing: -.035em;}
  h3 {font-size: 1.2rem !important; padding-top: .1rem !important;}
  [data-testid="stCaptionContainer"] {color: #a1afbf;}
  [data-testid="stTextInput"] input {background: #0b121c; border-radius: 9px;}
  [data-testid="stButton"] button, [data-testid="stDownloadButton"] button {border-radius: 9px; min-height: 2.65rem; font-weight: 600;}
  [data-testid="stButton"] button[kind="primary"]:not(:disabled) {color: #062422;}
  [data-testid="stButton"] button:disabled {color: #8493a5 !important; opacity: .65;}
  [data-testid="stAlert"] {padding: .65rem .8rem; border-radius: 10px;}
  [data-testid="stExpander"] {border-color: #273340; border-radius: 10px;}
  .veil-header {display:flex; align-items:center; justify-content:space-between; gap:20px; margin-bottom:1.5rem;}
  .veil-brand {font-size:2.35rem; font-weight:750; letter-spacing:-.07em; color:#f0f6fc; line-height:1.1;}
  .veil-brand span {color:#5ee0c4; padding-right:10px;}
  .veil-subtitle {color:#a1afbf; font-size:.95rem; margin-top:9px;}
  .veil-tag {color:#7be9d2; border:1px solid #28584f; background:#11312b; padding:7px 12px; border-radius:30px; font-size:.78rem; white-space:nowrap;}
  .veil-step {font-size:.7rem; color:#5ee0c4; letter-spacing:.14em; font-weight:700; margin-bottom:7px;}
  .veil-empty {min-height:235px; display:flex; flex-direction:column; justify-content:center; align-items:center; text-align:center; padding:20px; border:1px dashed #304052; border-radius:12px; background:#0d1520;}
  .veil-empty .symbol {color:#5ee0c4; font-size:2rem; margin-bottom:14px;}
  .veil-empty strong {color:#dfe9f5; font-size:1rem;}
  .veil-empty p {color:#91a1b5; font-size:.88rem; max-width:250px; margin:8px 0 0;}
  .veil-note {color:#a1afbf; font-size:.78rem; line-height:1.6; margin-top:14px;}
  @media(max-width: 850px) {.block-container {padding:1.6rem 1rem;} .veil-header {align-items:flex-start;} .veil-tag {display:none;} .veil-empty {min-height:150px;}}
</style>
<div class="veil-header">
  <div><div class="veil-brand"><span>◈</span>Veil</div>
  <div class="veil-subtitle">Explore your data. Share only the insights.</div></div>
  <div class="veil-tag">Temporary workspace · Aggregate results</div>
</div>
""", unsafe_allow_html=True)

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


data_col, analysis_col, results_col = st.columns([1, 1.15, 1.3], gap="medium")

with data_col, st.container(border=True):
    st.markdown('<div class="veil-step">01 / DATASET</div>', unsafe_allow_html=True)
    st.subheader("Choose your data")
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
        st.caption(filename)
    if mode == "Synthetic sample" and not file_error:
        st.success("Demo ready · 1,000 synthetic records", icon="✅")
    st.caption("Analyze score or attendance, grouped by department.")
    with st.expander("CSV format & privacy"):
        st.caption("Required columns: student_id, name, email, department, score, attendance.")
        st.code(json.dumps(APPROVED_SCHEMA, indent=2), language="json")
        st.caption("Raw records are never previewed or sent to the AI. Use synthetic data for the demo.")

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

with analysis_col, st.container(border=True):
    st.markdown('<div class="veil-step">02 / ANALYSIS</div>', unsafe_allow_html=True)
    st.subheader("Ask a question")
    question = st.text_input("What would you like to know?", value="Average score by department", placeholder="Average score by department")
    st.caption("Try average attendance or student count. Keep personal details out of your question.")
    if question != st.session_state.question_seen:
        st.session_state.question_seen = question
        st.session_state.plan_response = None
        st.session_state.plan_question = None
        st.session_state.plan_source = None

    can_plan = bool(question.strip() and source_id and not source_changed and not st.session_state.busy)
    if st.button("Preview analysis", disabled=not can_plan, width="stretch"):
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
            plan = response["plan"]
            operation = "Average " + str(plan.get("metric", "")) if plan.get("operation") == "mean" else "Student count"
            st.success(operation + " by department", icon="✅")
            with st.expander("Analysis details"):
                st.json(plan)
        else:
            st.error(str(response.get("error") or "The question could not be planned."))


    can_run = valid_plan and not source_changed and not st.session_state.busy and bool(csv_bytes)
    if st.button("Run analysis →", disabled=not can_run, type="primary", width="stretch"):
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

with results_col, st.container(border=True):
    st.markdown('<div class="veil-step">03 / RESULTS</div>', unsafe_allow_html=True)
    st.subheader("Your insights")
    if st.session_state.results is not None:
        result = st.session_state.results
        st.caption(f"Operation: {result.get('operation', 'unknown')} | Metric: {result.get('metric', 'unknown')}")
        if result.get("suppression_applied") is True:
            st.caption("✓ Groups with fewer than 5 records were omitted.")
        else:
            st.caption("No groups were below the suppression threshold.")
        # Only the aggregate rows returned by the service are shown, never uploaded records.
        rows = result["rows"]
        aggregate_df = pd.DataFrame(rows, columns=["department", "count", "value"])
        st.dataframe(aggregate_df, hide_index=True, width="stretch", height=220, column_config={"department": "Department", "count": "Records", "value": st.column_config.NumberColumn("Value", format="%.2f")})
        st.download_button("Download aggregate CSV", data=aggregate_df.to_csv(index=False).encode("utf-8"),
                           file_name="veil_aggregate.csv", mime="text/csv", width="stretch")

    else:
        st.markdown("""<div class="veil-empty"><div class="symbol">◈</div>
        <strong>Your summary will appear here</strong>
        <p>Choose a dataset, preview your analysis, then run it in a temporary workspace.</p></div>""", unsafe_allow_html=True)


with st.container(border=True):
    workspace_info, workspace_action = st.columns([3, 1], vertical_alignment="center")
    status = st.session_state.deletion_status
    with workspace_info:
        st.markdown("**Workspace** · " + status)
        if status == "Deletion failed":
            st.error(st.session_state.deletion_message)
        else:
            st.caption(st.session_state.deletion_message + ". Your aggregate report stays available after deletion.")
    with workspace_action:
        label = "Retry deletion" if status == "Deletion failed" else "Delete workspace"
        if st.button(label, disabled=st.session_state.busy or st.session_state.workspace_id is None, width="stretch"):
            st.session_state.busy = True
            try:
                attempt_delete()
            finally:
                st.session_state.busy = False
            st.rerun()

st.markdown('<div class="veil-note">Privacy note: groups smaller than five are suppressed. This is a basic disclosure precaution, not guaranteed anonymity. Uploaded records are not sent to the AI.</div>', unsafe_allow_html=True)

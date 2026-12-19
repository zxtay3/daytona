"""PERSON 1: Streamlit UI and integration. Start: streamlit run app.py"""
import csv
import io

import streamlit as st
from dotenv import load_dotenv

from contracts import APPROVED_SCHEMA, MAX_UPLOAD_BYTES
from planner import make_plan
from sample_data import make_sample_csv
from sandbox_service import WorkspaceCreationError, create_workspace, delete_workspace, run_analysis

load_dotenv()
st.set_page_config(page_title="Veil", page_icon="◈", layout="wide")

for key, default in {
    "workspace_id": None, "result": None, "plan_result": None,
    "plan_question": None, "sample": False, "deletion_message": None,
    "processing_error": None,
}.items():
    if key not in st.session_state:
        st.session_state[key] = default
s = st.session_state

st.title("Veil")
st.write("Sensitive data in. Filtered insights out. A temporary workspace for analysis.")
st.info("Integrated prototype: Qwen Cloud with local Codex fallback and Daytona processing. Use synthetic data only.")
st.caption("The app server temporarily handles uploads in memory. Uploaded records must never be sent to the model.")


def cleanup():
    try:
        response = delete_workspace(s.workspace_id)
    except Exception:
        response = {"deleted": False, "message": "Deletion could not be confirmed. Retry cleanup."}
    s.deletion_message = response
    if response["deleted"]:
        s.workspace_id = None


left, right = st.columns(2)
with left:
    st.subheader("1. Choose data")
    upload = st.file_uploader("Student CSV · maximum 10 MB", type=["csv"], disabled=bool(s.workspace_id))
    s.sample = st.checkbox("Use synthetic sample (1,000 records)", value=s.sample, disabled=bool(s.workspace_id))
    st.json(APPROVED_SCHEMA)
    st.caption("Only this approved schema and your question will be available to the model.")
    st.subheader("2. Ask a question")
    question = st.text_input("Ask about columns, without including personal details", value="Average score by department")
    st.caption("Examples: Average attendance by department · How many students are in each department?")
    if question != s.plan_question:
        s.plan_result = None
    if st.button("Preview analysis plan", disabled=bool(s.workspace_id)):
        try:
            with st.spinner("Planning your analysis…"):
                s.plan_result = make_plan(question)
            s.plan_question = question
        except Exception:
            st.error("Planner unavailable. No analysis was started.")
    if s.plan_result:
        with st.expander("What the AI receives"):
            st.code(s.plan_result["model_input"] or "No model request was sent.")
        if s.plan_result["ok"]:
            st.json(s.plan_result["plan"])
        else:
            st.error(s.plan_result["error"])

    ready = bool(s.plan_result and s.plan_result["ok"] and (s.sample or upload))
    if st.button("Run in Daytona", disabled=not ready or bool(s.workspace_id)):
        data = make_sample_csv() if s.sample else upload.getvalue()
        if not data or len(data) > MAX_UPLOAD_BYTES:
            st.error("Upload must be nonempty and at most 10 MB.")
        else:
            s.result = None
            s.processing_error = None
            s.deletion_message = None
            try:
                with st.spinner("Processing in Daytona…"):
                    s.workspace_id = create_workspace(data)
                    s.result = run_analysis(s.workspace_id, s.plan_result["plan"])
            except WorkspaceCreationError as exc:
                s.workspace_id = exc.workspace_id
                s.processing_error = str(exc)
                if s.workspace_id:
                    s.deletion_message = {"deleted": False, "message": "Setup cleanup is unconfirmed. Retry workspace deletion."}
            except RuntimeError as exc:
                # Service RuntimeErrors are deliberately sanitized at the boundary.
                s.processing_error = str(exc)
                if s.workspace_id:
                    cleanup()
            except Exception:
                s.processing_error = "Processing failed. No report was produced."
                if s.workspace_id:
                    cleanup()
            finally:
                del data
            st.rerun()

with right:
    st.subheader("3. Review and download")
    if s.processing_error:
        st.error(s.processing_error)
    st.caption("Groups smaller than five are suppressed. This is not a guarantee of anonymity.")
    if s.result:
        st.dataframe(s.result["rows"], use_container_width=True)
        if s.result["suppression_applied"]:
            st.info("Small-group results were omitted.")
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=["department", "count", "value"])
        writer.writeheader()
        writer.writerows(s.result["rows"])
        st.download_button("Download summary CSV", buffer.getvalue(), "veil-summary.csv", "text/csv")
    else:
        st.info("Your filtered summary will appear here.")

    st.subheader("Workspace")
    st.write("Active" if s.workspace_id else "No active workspace")
    if s.workspace_id and st.button("Delete workspace / retry cleanup"):
        with st.spinner("Deleting workspace…"):
            cleanup()
        st.rerun()
    if s.deletion_message:
        (st.success if s.deletion_message["deleted"] else st.error)(s.deletion_message["message"])
    st.caption("Deleting the workspace does not remove your original file or downloaded report.")

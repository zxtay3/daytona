# Veil

Veil is a hackathon prototype for temporary, sandboxed analysis of **synthetic** student records. A planner receives the user's question and an approved schema, **not raw CSV records**. Uploaded bytes are held in app-server memory and passed to the Daytona sandbox service. The interface displays aggregate results only.

> Small groups are suppressed. This is not a guarantee of anonymity.

This prototype does **not** guarantee anonymity, regulatory compliance, or permanent erasure across every provider system.

## Setup

Requires Python 3.12 and the three teammate-owned modules in the same directory:

- `planner.py`: `make_plan(question: str) -> dict`
- `sample_data.py`: `make_sample_csv() -> bytes`
- `sandbox_service.py`: `create_workspace(csv_bytes: bytes) -> str`, `run_analysis(workspace_id: str, plan: dict) -> dict`, `delete_workspace(workspace_id: str) -> dict`

Create a virtual environment and install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Set your Daytona API key in the terminal without storing it in source control:

```bash
read -s DAYTONA_API_KEY
export DAYTONA_API_KEY
```

Then start the app:

```bash
streamlit run app.py
```

## Demo

1. Select the synthetic sample or upload a CSV (10 MB maximum).
2. Ask a supported question, e.g. "What is the average score by department?"
3. Generate a plan and expand **What the AI receives** to inspect the exact serialized planner input.
4. Click **Run analysis**. The sandbox service creates or reuses one active workspace for the dataset.
5. View and download the aggregate CSV.
6. Click **Delete workspace** and check the actual result. Retry if deletion fails. The aggregate download remains available.

The app never previews raw rows or writes uploaded CSV bytes to local disk. Avoid deploying with server-side upload logging, persistent request-body storage, or caching of sensitive content. The backend handles the uploaded bytes temporarily in memory.

## Integration notes

The Streamlit UI imports teammate modules directly, with no demo stubs in the live workflow. The planner must enforce the approved schema and allowed analysis operations. The sandbox worker must implement suppression and safe execution; the UI does not independently validate those security properties. Coordinate any additional dependencies through `requirements.txt`.

Do not present the demo as production-ready security or guaranteed deletion across all systems.

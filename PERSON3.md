# Person 3 handoff: planner, synthetic data, and verification

`planner.make_plan(question)` implements the shared PlanResult contract.
No CSV argument, upload path, dataset access, or analysis results enter the planner.

## Provider selection

Copy `.env.example` to `.env` and keep credentials private.

- `PLANNER_PROVIDER=auto`: use Qwen when QWEN_API_KEY (or MODEL_API_KEY) exists;
  on provider errors, use the authenticated local Codex CLI. Without a Qwen key,
  use Codex directly. Rejected or malformed plans never trigger fallback.
- `PLANNER_PROVIDER=qwen`: Qwen only; fail explicitly on configuration/API errors.
- `PLANNER_PROVIDER=codex`: local CLI only, using its existing login.
- `MODEL_NAME=qwen-plus` and Singapore QwenCloud base URL are the defaults.
  The endpoint must match the key's region and product. A legacy Alibaba
  DashScope key may require a different URL from its own console.
- `CODEX_BIN` is optional when `codex` is on PATH. Run `codex login` if necessary.

Qwen uses JSON-object mode with thinking disabled and local structural validation.
Its HTTP timeout is 20 seconds. Codex has a 50-second subprocess timeout, a
structured output schema, a fresh temporary working directory, read-only sandbox,
no user configuration, and disabled shell/apps/browser/computer/image/agent tools.
The CLI still uses account authentication and is subject to that account's limits;
this is a local demo fallback, not a deployable shared authentication service.

The expandable model_input trace contains exact submitted messages and provider
attempts, including a sanitized fallback reason. It never contains keys. Codex
also has its own built-in system context; the trace shows application input only.
A failed attempt may not have reached the provider.

## Restrictions

Count or mean, grouped by department, over the entire dataset. No arbitrary code,
filters, ranking, identifiers or individual records. Conservative preflight
checks reject obvious prohibited requests before transmission; the model handles
semantic rejection and output is independently validated. This is not a general
PII detector or proof that an LLM will always interpret a question correctly.
Users must not paste records or personal details into the question field.
The execution service must also validate plans and enforce suppression.

## Examples

- Average score by department
- Average attendance by department
- How many students are in each department?
- Show all student emails → rejected before calling a provider
- Average score only for Engineering → unsupported (model rejection)

## Verification

```sh
.venv/bin/python -m unittest -v test_core test_planner
```

These tests use mocked provider responses; they do not require credits. They
check request contents, validation, provider failure/fallback, timeouts and CLI
isolation settings. They do not prove live-model semantic accuracy.

```sh
.venv/bin/python -c 'from dotenv import load_dotenv; load_dotenv(); from planner import make_plan; r=make_plan("Average score by department"); print({k:v for k,v in r.items() if k != "model_input"})'
.venv/bin/streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Sample data is reproducible and contains exactly one three-person department.
Person 2's arithmetic fixture: five scores 60,70,80,90,100 → mean 80; a separate
three-record department must be absent, including its count and label.

References:
- https://docs.qwencloud.com/developer-guides/getting-started/singapore-regional-access-information
- https://docs.qwencloud.com/developer-guides/text-generation/structured-output
- https://learn.chatgpt.com/docs/non-interactive-mode

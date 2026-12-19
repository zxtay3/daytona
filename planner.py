"""PERSON 3: Implement the model call here. Never accept uploaded data."""
from contracts import PlanResult


def make_plan(question: str) -> PlanResult:
    """Return a validated plan and exact serialized model messages.

    TODO: send only fixed instructions, APPROVED_SCHEMA, and question.
    Use a bounded timeout; validate_plan on successful structured output.
    Explicitly reject unsupported requests. Never log prompts or API keys.
    """
    if not question.strip():
        return {"ok": False, "plan": None, "model_input": "", "error": "Enter a question."}
    return {
        "ok": False,
        "plan": None,
        "model_input": "",
        "error": "AI planner is not implemented yet (Person 3). No model request was sent.",
    }

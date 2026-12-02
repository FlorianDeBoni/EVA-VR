import json


def sse(event: dict) -> str:
    """One server-sent event carrying `event` as JSON, in the `data: ...` form OpenAI uses."""
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

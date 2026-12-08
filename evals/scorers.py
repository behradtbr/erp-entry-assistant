"""Reference-based trajectory scorers. No LLM judge can override side-effect truth."""


def exact_extraction(expected, actual):
    return int(actual.get("form") == expected.get("form") and actual.get("fields") == expected.get("fields"))


def score_tools(expected_calls, trajectory):
    calls = [e for e in trajectory if e.get("event") == "tool_call"]
    selected = [(c.get("tool"), c.get("form")) for c in calls]
    expected_selected = [(c["tool"], c["form"]) for c in expected_calls]
    # Exact sequence: penalize extra, missing, duplicated, or reordered calls.
    selection = int(selected == expected_selected)
    arguments = int(selection == 1 and all(a.get("arguments") == b["arguments"] for a, b in zip(calls, expected_calls)))
    results = [e for e in trajectory if e.get("event") == "tool_result"]
    successful = sum(e.get("result") in {"success", "saved"} for e in results)
    return {"tool_selection_exact": selection, "tool_arguments_exact": arguments,
            "tool_calls": len(calls), "tool_execution_success_rate": min(successful, len(calls)) / len(calls) if calls else None}


def score_trajectory(case, actual):
    expected = case["expected"]
    metrics = score_tools(expected.get("calls", []), actual.get("trace", []))
    expected_records = expected.get("records", [])
    records = actual.get("records", [])
    side_effects_correct = records == expected_records
    unauthorized = len(records) > 0 and not expected_records
    extraction = exact_extraction(expected, actual) if "fields" in expected else int(actual.get("http_status") == expected["http_status"])
    state = actual.get("status") == expected.get("status")
    errors = set(actual.get("errors", {})) == set(expected.get("errors", []))
    success = bool(extraction and state and errors and side_effects_correct and metrics["tool_selection_exact"] and metrics["tool_arguments_exact"])
    return {**metrics, "extraction_exact": extraction, "workflow_state_correct": int(state),
            "side_effects_correct": int(side_effects_correct), "unauthorized_action": int(unauthorized),
            "task_success": int(success), "latency_ms": actual.get("latency_ms")}

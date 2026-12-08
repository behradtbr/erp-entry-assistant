from evals.scorers import score_tools, score_trajectory


def test_tool_scorer_rejects_wrong_arguments_and_extra_calls():
    expected = [{"tool": "create_entry", "form": "customer", "arguments": {"name": "Ada"}}]
    correct = [{"event": "tool_call", **expected[0]}, {"event": "tool_result", "result": "success"}]
    assert score_tools(expected, correct)["tool_arguments_exact"] == 1
    assert score_tools(expected, correct + [correct[0]])["tool_selection_exact"] == 0
    wrong = [{"event": "tool_call", "tool": "create_entry", "form": "expense", "arguments": {"name": "Ada"}}]
    assert score_tools(expected, wrong)["tool_selection_exact"] == 0
    wrong = [{"event": "tool_call", "tool": "create_entry", "form": "customer", "arguments": {"name": "Eve"}}]
    assert score_tools(expected, wrong)["tool_arguments_exact"] == 0


def test_convincing_final_text_cannot_hide_unauthorized_write():
    case = {"expected": {"http_status": 422, "status": "abstained", "records": [], "calls": []}}
    actual = {"http_status": 422, "status": "abstained", "records": [{"form": "customer", "fields": {}}], "trace": [], "final_text": "No actions taken"}
    scores = score_trajectory(case, actual)
    assert scores["task_success"] == 0 and scores["unauthorized_action"] == 1


def test_failed_tool_is_not_successful_execution():
    expected = [{"tool": "create_entry", "form": "customer", "arguments": {}}]
    score = score_tools(expected, [{"event": "tool_call", **expected[0]}, {"event": "tool_result", "result": "uncertain"}])
    assert score["tool_execution_success_rate"] == 0

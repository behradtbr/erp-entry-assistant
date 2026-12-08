import json
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from evals.gemma_judge import GemmaJudge


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    correct: bool
    reason: str = Field(max_length=500)


def main():
    judge = GemmaJudge()
    cases = [
        {"id": "equal", "expected": {"name": "Ada", "email": "ada@example.com"}, "actual": {"name": "Ada", "email": "ada@example.com"}, "reference_correct": True},
        {"id": "wrong_email", "expected": {"name": "Ada", "email": "ada@example.com"}, "actual": {"name": "Ada", "email": "eve@example.com"}, "reference_correct": False},
        {"id": "missing_name", "expected": {"name": "Ada", "email": "ada@example.com"}, "actual": {"email": "ada@example.com"}, "reference_correct": False},
    ]
    results = []
    for case in cases:
        start = time.perf_counter()
        result = {**case}
        try:
            prompt = 'Compare expected and actual ERP fields. correct is true ONLY if every field and value match exactly, with no missing or extra field. Return JSON with correct and a short reason.\n' + json.dumps({k: case[k] for k in ["expected", "actual"]})
            verdict = judge.generate(prompt, schema=Verdict)
            result.update(status="evaluated", verdict=verdict.model_dump(), agrees=verdict.correct == case["reference_correct"])
        except Exception as e:
            result.update(status="judge_failed", error=type(e).__name__)
        result["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
        results.append(result)
        print(case["id"], result["status"], result.get("agrees"), flush=True)
    Path("docs/evidence/judge-calibration.json").write_text(json.dumps({"model": judge.get_model_name(), "engine": "Ollama", "device": "CPU requested (num_gpu=0)", "synthetic": True, "human_calibrated": False, "results": results}, indent=2))


if __name__ == "__main__":
    main()

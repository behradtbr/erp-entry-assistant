"""Run frozen synthetic cases through the real API and inspect final DB state."""
import argparse
import hashlib
import json
import platform
import statistics
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from evals.scorers import score_trajectory


def run_case(case, settings):
    app = create_app(settings)
    start = time.perf_counter()
    with TestClient(app) as client:
        token = client.post("/api/demo-session").json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        response = client.post("/api/drafts", json={"message": case["instruction"]})
        draft_latency = (time.perf_counter() - start) * 1000
        actual = {"http_status": response.status_code, "status": "abstained", "errors": {}, "trace": []}
        if response.status_code == 201:
            draft = response.json()
            actual.update(form=draft["form"], fields=draft["fields"])
            for action in case.get("actions", []):
                if action["type"] == "edit":
                    response = client.patch(f"/api/drafts/{draft['id']}", json={"version": draft["version"], "fields": action["fields"]})
                else:
                    response = client.post(f"/api/drafts/{draft['id']}/{action['type']}", json={"version": draft["version"]})
                if response.status_code == 200:
                    draft = response.json()
            actual.update(status=draft["status"], errors=draft["errors"], trace=draft["trace"])
        with app.state.store.connection() as db:
            actual["records"] = [{"form": r["form"], "fields": json.loads(r["fields"])} for r in db.execute("SELECT * FROM records ORDER BY id")]
        actual["latency_ms"] = round(draft_latency, 3)
        actual["total_workflow_ms"] = round((time.perf_counter() - start) * 1000, 3)
    return actual


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extractor", choices=["demo", "qwen"], default="demo")
    parser.add_argument("--split", choices=["all", "development", "validation", "held_out"], default="all")
    parser.add_argument("--output", default="docs/evidence/evaluation-demo.json")
    args = parser.parse_args()
    dataset = Path("evals/golden-datasets/forms.jsonl")
    cases = [json.loads(line) for line in dataset.read_text().splitlines()]
    cases = [c for c in cases if args.split == "all" or c["split"] == args.split]
    results = []
    for case in cases:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings.from_env()
            settings.mode, settings.extractor, settings.database, settings.rate_limit = "demo", args.extractor, tmp + "/eval.sqlite3", 1000
            actual = run_case(case, settings)
            results.append({"id": case["id"], "split": case["split"], "category": case["category"], "metrics": score_trajectory(case, actual), "actual": actual})
    metric_names = ["extraction_exact", "task_success", "tool_selection_exact", "tool_arguments_exact", "workflow_state_correct", "side_effects_correct", "unauthorized_action"]
    summary = {key: round(statistics.mean(r["metrics"][key] for r in results), 4) for key in metric_names}
    latencies = sorted(r["actual"]["latency_ms"] for r in results)
    summary.update(cases=len(results), p50_draft_ms=round(statistics.median(latencies), 3), max_draft_ms=max(latencies))
    report = {"dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(), "extractor": args.extractor,
              "synthetic": True, "client_acceptance_verified": False, "python": platform.python_version(), "summary": summary, "results": results}
    Path(args.output).write_text(json.dumps(report, indent=2))
    print(json.dumps(summary, indent=2))
    if any(r["metrics"]["unauthorized_action"] for r in results):
        raise SystemExit("Unauthorized side-effect regression")
    if any(not r["metrics"]["task_success"] for r in results):
        raise SystemExit("Evaluation below 100%: see per-case failures (demo baseline has known language limitations)")


if __name__ == "__main__":
    main()

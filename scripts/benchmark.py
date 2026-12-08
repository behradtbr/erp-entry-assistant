"""Measure real loopback HTTP demo API, excluding model inference and browser rendering."""
import concurrent.futures
import json
import math
import socket
import statistics
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn

from app.main import create_app
from app.settings import Settings


def distribution(values):
    values = sorted(values)
    return {"samples": len(values), "p50_ms": round(statistics.median(values), 3),
            "p95_ms": round(values[math.ceil(.95 * len(values)) - 1], 3),
            "p99_ms": round(values[math.ceil(.99 * len(values)) - 1], 3)}


def main():
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(Settings(database=tmp + "/bench.sqlite3", rate_limit=10000))
        sock = socket.socket(); sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=15, trust_env=False) as client:
            deadline = time.monotonic() + 10
            while not server.started:
                if time.monotonic() > deadline:
                    raise RuntimeError("Benchmark server did not start")
                time.sleep(.02)
            client.headers["Authorization"] = "Bearer " + client.post("/api/demo-session").json()["token"]
            report = {"scope": "synthetic demo extraction + SQLite ERP; loopback HTTP; no live Qwen", "quantiles": "nearest rank; >=100 requests per condition", "conditions": []}
            def once(i):
                start = time.perf_counter()
                r = client.post("/api/drafts", json={"message": f"Create a customer; name: Bench {i}; email: bench{i}@example.com"})
                r.raise_for_status(); draft = r.json()
                prepared = time.perf_counter()
                r = client.post(f"/api/drafts/{draft['id']}/confirm", json={"version": draft["version"]})
                r.raise_for_status(); assert r.json()["status"] == "saved"
                end = time.perf_counter()
                return (prepared - start) * 1000, (end - prepared) * 1000, (end - start) * 1000
            once(-1)  # warm-up excluded
            try:
                for concurrency in [1, 4]:
                    start = time.perf_counter()
                    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                        rows = list(pool.map(once, range(100)))
                    elapsed = time.perf_counter() - start
                    report["conditions"].append({"concurrency": concurrency, "draft": distribution([r[0] for r in rows]), "save": distribution([r[1] for r in rows]), "whole_workflow": distribution([r[2] for r in rows]), "workflows_per_second": round(100 / elapsed, 2), "failures": 0})
            finally:
                server.should_exit = True
                thread.join(timeout=10)
        Path("docs/evidence/benchmark-demo.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

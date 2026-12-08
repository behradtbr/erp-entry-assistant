# ERP Entry Desk

Turn structured text into validated, reviewable ERP records with a local sandbox and REST or GraphQL adapters.

[Open the browser demo](https://behradtbr.github.io/erp-entry-assistant/) · [Demo source](demo/)

The local sandbox writes to its own SQLite database. Production integration requires the target ERP schema, authentication and model setup.

[![ERP Entry Desk screenshot](demo/screenshots/01-desktop-customer-review.png)](https://behradtbr.github.io/erp-entry-assistant/)

## Get the code

```bash
git clone https://github.com/behradtbr/erp-entry-assistant.git
cd erp-entry-assistant
```

This prototype demonstrates typed validation, reviewable drafts, isolated sandbox writes and authenticated REST/GraphQL adapters.

## Run locally

Python 3.11+ and [uv](https://docs.astral.sh/uv/) are required for the locked setup:

```sh
uv sync --frozen --extra test
uv run --frozen uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8077
```

Open `http://127.0.0.1:8077`, choose **Open demo workspace**, choose an example, prepare, review and save. The demo parser supports labeled fields separated by semicolons and the customer sentence shown in the input placeholder. It does not represent Qwen inference or general language accuracy. Example schemas are in `config/forms.json`. No client data is included. Use one application worker for this SQLite prototype.

Alternative: `python -m venv .venv`, activate it, then `pip install -e '.[test]'`. Docker: `docker compose up --build`; the UI binds to loopback only. Runtime dependency versions are pinned and `uv.lock` records the environment.

## Verify

```sh
uv run --frozen pytest -q --junitxml=docs/evidence/tests.xml
uv run --frozen python -m evals.run
uv run --frozen python -m scripts.benchmark
uv run --frozen playwright install chromium
uv run --frozen python -m scripts.browser_check
```

The demo evaluation deliberately contains free-language challenges it cannot handle; a nonzero exit and failed cases are expected and documented. Do not remove them to inflate results. For an installed Chromium, `BROWSER_EXECUTABLE=/path/to/chrome` avoids downloading another browser.

## Real ERP integration

See [deployment and authentication](docs/deployment-guide.md), [project status](docs/project-status.md) and [architecture](docs/architecture.md). Production mode fails closed unless Qwen extraction and HTTPS ERP/auth endpoints are configured. The included schemas and static GraphQL mutations must be replaced by the real ERP contract. No training, >95% client accuracy, live Qwen latency or production deployment is claimed.

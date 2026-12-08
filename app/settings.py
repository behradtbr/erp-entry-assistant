import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    mode: str = "demo"
    extractor: str = "demo"
    database: str = "data/erp-assistant.sqlite3"
    forms_path: str = str(ROOT / "config/forms.json")
    erp_url: str = ""
    auth_url: str = ""
    transport: str = "rest"
    model_url: str = "http://127.0.0.1:8000/v1"
    model: str = "Qwen/Qwen3.6-27B"
    model_timeout: float = 15
    erp_timeout: float = 5
    draft_ttl: int = 1800
    rate_limit: int = 30

    @classmethod
    def from_env(cls):
        defaults = cls()
        args = {}
        for key in cls.__dataclass_fields__:
            value = os.getenv("ERP_" + key.upper())
            if value is not None:
                args[key] = type(getattr(defaults, key))(value)
        return cls(**args)

    def validate(self):
        if self.mode not in {"demo", "production"} or self.extractor not in {"demo", "qwen"}:
            raise ValueError("Invalid operating mode or extractor")
        if self.transport not in {"rest", "graphql"}:
            raise ValueError("Invalid ERP transport")
        if self.mode == "production":
            if self.extractor != "qwen":
                raise ValueError("Production requires the configured Qwen extractor")
            for url in [self.erp_url, self.auth_url]:
                parsed = urlparse(url)
                if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                    raise ValueError("Production ERP and authentication URLs require HTTPS without URL credentials")
        for value in [self.model_timeout, self.erp_timeout, self.draft_ttl, self.rate_limit]:
            if value <= 0:
                raise ValueError("Budgets must be positive")

    def forms(self):
        forms = json.loads(Path(self.forms_path).read_text())
        if not forms:
            raise ValueError("At least one form must be configured")
        for name, form in forms.items():
            path = form["path"]
            if not path.startswith("/") or ".." in path or "?" in path or "#" in path or "\\" in path or "//" in path:
                raise ValueError("ERP paths must be allowlisted relative paths")
            if not form.get("fields") or not form.get("permission"):
                raise ValueError(f"Invalid form: {name}")
            for field in form["fields"].values():
                if field["type"] not in {"string", "email", "integer", "decimal", "date", "enum"}:
                    raise ValueError("Unsupported field type")
        return forms

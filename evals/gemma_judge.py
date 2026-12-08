"""Optional local DeepEval adapter; deterministic reference scorers remain authoritative.

Run with a Python environment containing DeepEval (verified here with 4.3.2).
No cloud API, model download, or GPU preemption is performed.
"""
import asyncio
import os

import httpx
from deepeval.models.base_model import DeepEvalBaseLLM


class GemmaJudge(DeepEvalBaseLLM):
    def __init__(self, url=None, timeout=60):
        self.url = (url or os.getenv("JUDGE_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.timeout = timeout
        super().__init__(model="rag-deepeval-gemma3:4b-q4")

    def load_model(self):
        return self.name

    def get_model_name(self):
        return self.name

    def generate(self, prompt, schema=None, **kwargs):
        payload = {"model": self.name, "prompt": prompt, "stream": False, "keep_alive": 0,
                   "options": {"temperature": 0, "num_predict": 256, "num_ctx": 2048, "num_gpu": 0}}
        if schema is not None:
            payload["format"] = schema.model_json_schema()
        with httpx.Client(timeout=self.timeout, trust_env=False) as client:
            response = client.post(self.url + "/api/generate", json=payload)
        response.raise_for_status()
        result = response.json()
        if result.get("model") != self.name:
            raise ValueError("Unexpected judge model identity")
        output = result["response"]
        return schema.model_validate_json(output) if schema is not None else output

    async def a_generate(self, prompt, schema=None, **kwargs):
        return await asyncio.to_thread(self.generate, prompt, schema=schema, **kwargs)

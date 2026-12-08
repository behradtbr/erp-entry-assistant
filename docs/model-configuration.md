# Actual local model discovery

Discovery performed during this engagement; no large model downloaded, other workloads stopped, or generation model substituted.

| Item | Observed |
|---|---|
| GPU | NVIDIA GeForce RTX 5090, 32607 MiB, driver 580.126.09 |
| GPU allocation at discovery | 29469 MiB occupied by two unrelated Python processes; about 3138 MiB available |
| Host Python | 3.13.5; PyTorch 2.9.1+cu128 |
| Shared llm_new environment | PyTorch 2.12.1+cu130, Transformers 5.20.2, BitsAndBytes 0.49.2, DeepEval 4.3.2; vLLM absent |
| Current application interpreter at discovery | No vLLM, BitsAndBytes or DeepEval; app is CPU web software |
| Qwen cache | `Qwen/Qwen3.6-27B`, snapshot `8f33b98937c6031bb49e713dee3e8e185aafd26f` |
| Qwen format | 15 Hugging Face safetensors shards; config architecture `Qwen3_5ForConditionalGeneration`, model_type `qwen3_5`, text dtype `bfloat16`; no quantization metadata observed |
| Qwen tokenizer | Qwen2Tokenizer, local JSON/chat template artifacts; schema/tool behavior not live-verified |
| Ollama | 0.21.2; local endpoint 127.0.0.1:11434 |
| Gemma tag | `rag-deepeval-gemma3:4b-q4`, GGUF Q4_K_M, 3.9B, digest `3eb76c18cfa1ac221ea17af85f014f069d382259daba79c6f67d698f5f85c3e1` |
| Other Ollama Qwen tag | qwen3.5:27b exists; **not** the designated Qwen3.6 and not used as a replacement |

BF16 Qwen weights cannot fit into currently free GPU memory. NF4 is an intended runtime quantization, not the observed cache format. Loading 4-bit weights still requires substantial weight/runtime/KV memory and dedicated headroom; no successful NF4 or vLLM load is claimed. A shared environment having BitsAndBytes does not validate vLLM architecture/kernel support. The RTX compute stack, quantized loading and concurrency must be verified together when GPU capacity is available.

The application uses a configurable OpenAI-compatible adapter with temperature=0, max_tokens=512, structured JSON schema, one extraction call, a 15-second configurable timeout and no hidden fallback. Schema parsing, model identity mismatch, malformed output and timeout handling are tested through transport fixtures. A live endpoint responding as `Qwen/Qwen3.6-27B` must be provisioned and checked before client acceptance.

Gemma is a real Ollama GGUF deployment, so the optional DeepEvalBaseLLM adapter preserves that supported endpoint rather than treating an Ollama tag as a vLLM path. CPU-only calibration was executed. It returned two parsed verdicts, one incorrect, and one timeout; deterministic scoring remains authoritative. This is a three-case adapter/calibration probe, not a reliable estimate of judge quality.

Primary references: [vLLM quantization](https://docs.vllm.ai/en/latest/features/quantization/), [DeepEval custom LLM interface](https://deepeval.com/guides/guides-using-custom-llms), [Ollama API](https://github.com/ollama/ollama/blob/main/docs/api.md). These describe configuration interfaces; they are not evidence of a working vLLM deployment on this host.

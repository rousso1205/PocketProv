# LLM Client

The LLM client layer provides a replaceable local text-generation abstraction.
It does not implement article relevance, residue extraction, pocket extraction,
target attribution, or biological prompting.

## Interface

`LLMRequest` carries:

- prompt text;
- optional model override;
- optional endpoint override;
- optional timeout and retry overrides;
- structured JSON mode preference;
- request metadata.

`LLMResponse` returns:

- raw provider response text;
- model name;
- endpoint;
- provider name;
- request metadata;
- response metadata.

Prompts and responses are not saved to disk by default.

## Ollama

`OllamaClient` calls an Ollama-compatible local endpoint:

```text
POST <base_url>/api/generate
```

It uses configured model name, base URL, timeout, retry count, and JSON response
mode. No API key is required.

Retries are limited to temporary connection failures, timeouts, request errors,
and server status codes `500`, `502`, `503`, and `504`. Client errors such as
`400` are not retried.

## Fake Client

`FakeLLMClient` has a fixed response queue and performs no network access. It
returns deterministic metadata and raises a typed error when responses are
exhausted.

## Security

This layer must not log full article text, prompts, responses, or secrets. It
must not call GROBID or persist request/response text by default.

## Scientific Boundary

This layer is provider plumbing only. Downstream scientific modules may use it
later for relevance classification or extraction, but those workflows are not
implemented here.

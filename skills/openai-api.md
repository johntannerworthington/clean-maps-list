---
name: openai-api
description: Calling the OpenAI API from Python for bulk yes/no checks and labels (gpt-5-mini, structured JSON answers, caching, and making the model prove each answer with a quote from the page). Use when writing or running code that asks an AI model to judge website text.
---

# OpenAI API

Used here to read a company's website text and answer one question about it. Key: `OPENAI_API_KEY` in `.env`.

`POST https://api.openai.com/v1/chat/completions` with header `Authorization: Bearer <OPENAI_API_KEY>`.

## Models

| Model | Use it for | What we saw |
|---|---|---|
| `gpt-5-nano` | Cheap labels from a short name | Cheaper, and less careful. In our tests on another project it sometimes invented things, so check its yes answers against their quotes |
| `gpt-5-mini` | **Reading website text** | The default here. About a tenth of a cent per site in our runs |

- gpt-5 models: send `"reasoning_effort": "low"` (what `qualify.py` sends) and no `temperature` (they reject it). Newer models exist: check https://platform.openai.com/docs/models for current names and prices, and add the price to `OPENAI_PRICE` in `qualify.py` to see a cost estimate.
- Before changing models on a big run, send the same 50 to 200 rows to both and read where they disagree.

## Always ask for a structured answer

Send `response_format` with a strict JSON schema, then parse the reply as JSON.

```python
FIT = {"type": "json_schema", "json_schema": {"name": "fit", "strict": True, "schema": {
    "type": "object", "additionalProperties": False, "required": ["fit", "quote", "reason"],
    "properties": {"fit": {"type": "string", "enum": ["yes", "no", "unclear"]},
                   "quote": {"type": "string"}, "reason": {"type": "string"}}}}}
```

Strict mode needs every property in `required` and `"additionalProperties": false` on every object.

## Make it quote the page (this is the important part)

1. Every "yes" needs a short quote copied from the page.
2. The code checks that the quote really is in the text the model was shown.
3. If it is not, the answer does not count.

Without this check a cheap model will say yes to almost anything.

## Prompt rules that cut mistakes

- Say exactly what counts and what does not count.
- "Judge only from the text given."
- Give it a way out: "unclear" when the page is empty, parked or does not say.
- Send about 9,000 characters (the script uses `HOME_CHARS`) of the page plus the site's link paths (`/services/parking-lots`). Link paths are
  strong evidence and cost very little.

## Errors

- 429 with `insufficient_quota` means the account is out of credit. Stop the run; do not retry.
- Other 429s and 5xx are passing faults: wait and retry.
- Save every answer in the cache with the model name, so a rerun pays for nothing.

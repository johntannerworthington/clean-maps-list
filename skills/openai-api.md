---
name: openai-api
description: Calling the OpenAI API from Python for bulk yes/no checks and labels (gpt-6-luna, structured JSON answers, caching, and making the model prove each answer with a quote from the page). Use when writing or running code that asks an AI model to judge website text.
---

# OpenAI API

Used here to read a company's website text and answer one question about it. Key: `OPENAI_API_KEY` in `.env`.

`POST https://api.openai.com/v1/chat/completions` with header `Authorization: Bearer <OPENAI_API_KEY>`.

## Models

| Model | Use it for | What we saw |
|---|---|---|
| `gpt-6-luna` | **Reading website text** | The default here. About 25 cents per 1,000 websites in our run |
| `gpt-6.1-terra` | A small list where a mistake is expensive | Ten times the price of luna. Try both on the same 200 rows first |

- OpenAI switched off `gpt-5`, `gpt-5-mini` and `gpt-5-nano` on 11 December 2026. A call to one of them now fails with "has
  been deprecated". When a model name stops working, look at https://platform.openai.com/docs/deprecations for the replacement,
  put it in `MODEL` in `qualify.py`, and run the same 25 rows again before you run the whole list.
- gpt-6 models: send `"reasoning_effort": "low"` (what `qualify.py` sends) and no `temperature` (they reject it). For the price of
  another model, add it to `OPENAI_PRICE` in `qualify.py`.
- gpt-6 models keep the text of every question for 30 minutes unless you say otherwise, and bill it at 1.25 times the price. Every
  website is read once, so that is money for nothing. `qualify.py` switches it off with
  `"prompt_cache_options": {"mode": "explicit"}`.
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
3. If it is not, the model hears what was wrong and gets one more try. If the quote is still not there, the answer does not count.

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

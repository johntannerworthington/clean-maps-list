---
name: parallel-api
description: Calling Parallel (parallel.ai) Extract from Python to read web pages in bulk (20 URLs per call, $1 per 1,000 pages), with caching and out-of-credit handling. Optional in this folder: used only after ListMiner, and only when a Parallel key is set.
---

# Parallel Extract API

Parallel reads web pages and returns them as text. In this folder it is an optional second reader. Your own
computer reads the websites first and ListMiner reads the ones it could not. Only when a Parallel key is in `.env`
are the pages ListMiner could not read sent to Parallel as well. You do not need it. Key: `PARALLEL_API_KEY` in `.env`. Docs: https://docs.parallel.ai

Headers:

```
x-api-key: <PARALLEL_API_KEY>
Content-Type: application/json
```

## Limits and price

- `POST https://api.parallel.ai/v1/extract`, up to **20 URLs per call**, 600 calls a minute.
- **$1 per 1,000 pages**, billed per URL. The balance is prepaid.

## Status codes

| Code | Meaning | What to do |
|---|---|---|
| 200 | OK | Pages that failed are listed in `errors[]`, still with status 200 |
| 401 / 403 | Bad key | Stop |
| **402** | **Balance is empty** | **Stop at once.** Never write a failed fetch as an empty page |
| 422 | The request body is the wrong shape | Stop and print the message |
| 429 / 5xx / network error | A passing fault | Wait and retry up to 4 times, then leave it out of the cache so the next run retries |

## Request

```json
{"urls": ["https://a.com", "https://b.com"],
 "advanced_settings": {"full_content": {"max_chars_per_result": 30000}, "links": true}}
```

- `full_content` returns the whole page as markdown, cut off at the limit.
- `links: true` returns the page's links. The menu links show which service pages a site has.

## Response

```json
{"results": [{"url": "https://a.com/", "title": "...", "excerpts": ["..."],
              "full_content": "markdown ...", "links": ["https://a.com/services"]}],
 "errors":  [{"url": "https://b.com/", "error_type": "fetch_error"}]}
```

- Match results back to what you sent on a normalized URL (lower case, no `https://`, no `www.`, no trailing slash).
  The `url` that comes back can differ slightly.
- Page text is `title` + `full_content`. If `full_content` is empty, use the excerpts.

## What we learned

- Try a plain request from your own computer first. It is free, and on our test it read 75 in 100 small-business
  websites (we have seen 60 to 75). Send Parallel only the ones that fail: refused (403), almost no text without
  JavaScript, a bot check page, or a site that would not connect. Parallel's docs say Extract turns any public URL
  into clean markdown, including JavaScript-heavy pages. We could not verify whether a failed page is billed, so
  do not assume it is free.

- Cache every page by its host and never fetch it twice.

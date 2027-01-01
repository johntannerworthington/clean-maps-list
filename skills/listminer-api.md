---
name: listminer-api
description: Calling the ListMiner page API from Python to read web pages (one call per page, 1 credit for 20 new pages, failed pages are free), with caching and out-of-credit handling. Use when fetching or reading many websites.
---

# ListMiner page API

ListMiner is our own software, and it is what we use inside our own company. It finds the people and emails behind a company website, and it can also hand you any
public page. Here it is the page reader: your list has the websites, ListMiner reads them.
Key: `LISTMINER_API_KEY` in `.env`. Everything it can do is written for AI agents in https://listminer.com/llms.txt: read that
file when you need more than what is here.

Getting a key: sign up at https://listminer.com/signup (a new account comes with free credits, no card), log in, open API Keys,
click Create, and copy the key.

Headers:

```
X-API-Key: <LISTMINER_API_KEY>
Content-Type: application/json
Idempotency-Key: <a new random id for every page, the same one when you retry>
```

## Limits and price

- `POST https://api.prod.cold-email.softwaredoes.com/api/v1/html`: **one page per call**, 600 calls a minute, 50 at once.
  Give it 90 seconds before you give up.
- **1 credit for 20 new pages** ($0.01, so $0.50 for 1,000 pages). A page that fails is free. A page you already paid for is
  free again for at least 30 days.
- `GET https://api.prod.cold-email.softwaredoes.com/api/v1/batch/balance` shows the credits left. Free.
- Thousands of pages at once: `POST /batch/html` takes up to 10,000 addresses in one call. See llms.txt.

## Status codes

| Code | Meaning | What to do |
|---|---|---|
| 200 | Answered | Look at `status`: `success`, or `failed` with a reason in `error.code` |
| 401 | Bad key | Stop |
| **402** | **No credits left** | **Stop at once.** Never write a failed page as an empty one |
| 422 | The request body is the wrong shape | Stop and print the message |
| 429 / 503 | Too fast, or busy | Wait for `Retry-After`, then try again with the same `Idempotency-Key` |

A failed page is not a call error. Try it again only when `error.retryable` is true. `blocked_by_site`, `dns_error`, `not_html`
and the like will not get better.

## Request

```json
{"url": "https://acme.com", "formats": ["html"]}
```

`formats` can hold `html`, `text`, `markdown` and `metadata`. We take the HTML and pull the text and the links out ourselves, so
the model always gets a page in the same shape.

## Response

```json
{"status": "success", "final_url": "https://www.acme.com/", "html": "<!doctype html>...", "rendered": false,
 "error": null}
```

- `final_url` is where the page really is, after redirects.
- `rendered: true` means the page was an empty shell and ListMiner opened it in a browser first. Same price.
- Read fields by name and ignore the ones you don't know. New ones may be added.

## What we learned

- Send every website to ListMiner: $0.50 for 1,000 pages, and a page that fails is free.
- Some websites show a bot check to everybody. ListMiner does not trick its way past it: the page comes back as failed, and it
  costs nothing. Look at those yourself if there are only a few.
- Cache every page by its host and never fetch it twice.

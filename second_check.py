#!/usr/bin/env python3
"""
second_check.py: a second, stricter look at the companies qualify.py did not rule out.

  qualify.py asks one wide question and keeps too many on purpose. This script reads the saved homepage again, plus up to two
  more pages of the same website (products, shop, about), and sorts what is left into four piles: clear, probable, not sure, no.
  It also says how badly each company needs what you sell.
  The rules come from strict.md, which you write. Every "clear" needs a quote from the website.

usage:
  python3 second_check.py out/my_list_qualified.csv --estimate     what it costs, spends nothing
  python3 second_check.py out/my_list_qualified.csv --sample 25    try 25 rows picked at random first
  python3 second_check.py out/my_list_qualified.csv                every row that is not a no

Output: out/<file>_checked.csv (every row) and out/<file>_clear_and_probable.csv (the ones to spend money on, best first).
It uses the pages and the keys qualify.py already has. Standard library only.
"""
import argparse, collections, csv, json, os, pathlib, random, re, sys, time

from qualify import (ABOUT_PER_SITE, HERE, HOME_CHARS, MODEL, OPENAI_PRICE, PAGE_CHARS, Cache, Limiter, Pages, Stop, detect_columns,
                     hash_text, link_paths, load_env, own_site, pool, post, schema, section_with)

PILES = ['clear', 'probable', 'not sure', 'no']
NEEDS = ['strong', 'medium', 'weak', 'none']
ADDED = ['verdict', 'need', 'proof', 'why']
WORDS = 'product, shop, collection, solution, equipment, about'      # which other pages it reads, first choice first
SYSTEM = """Somebody is building a sales list. A first, wide check said this company might be a fit. Now be strict.

WHAT THE SELLER WROTE:
{rules}

How to answer:
- Judge only from the text and LINK PATHS you are given. Do not use anything you know from elsewhere.
- verdict:
  "clear" = the text shows every point under "Must be true", and no point under "Never" applies.
  "probable" = the right kind of company, but one point is only likely and not said in the text. Say which one in why.
  "not sure" = the text does not say enough, or it is not about the company (parked, for sale, a login or error page).
  "no" = the text shows that a point under "Must be true" is false, or that a point under "Never" applies.
- need: how badly this company needs what the seller sells, by the seller's own words. "none" when the verdict is no.
- quote: 3 to 12 words in a row, copied exactly from the text or the link paths, that show it best. For "clear" the
  quote has to name the product or service that makes the company a fit. Empty when the verdict is "not sure".
- why: one short sentence in plain words."""
ANSWER = schema('second_check', {'verdict': {'type': 'string', 'enum': PILES}, 'need': {'type': 'string', 'enum': NEEDS},
                                 'quote': {'type': 'string'}, 'why': {'type': 'string'}})


def more_pages(paths, words, most=2):
    """Up to two more pages worth reading: for each word in order, the shortest link that has it."""
    out = []
    for word in words:
        hits = sorted((p for p in paths if word in p.lower() and p not in out), key=len)
        if hits and len(out) < most:
            out.append(hits[0])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('csv', help='the file qualify.py wrote (it ends in _qualified.csv)')
    ap.add_argument('--rules', default=str(HERE / 'strict.md'), help='the file with your strict rules (default strict.md)')
    ap.add_argument('--sample', type=int, default=0, help='N rows picked at random (always the same ones)')
    ap.add_argument('--all', action='store_true', help='check the rows marked no as well')
    ap.add_argument('--pages', default=WORDS, help='words in the address of the other pages it reads, or none')
    ap.add_argument('--model', default=MODEL)
    ap.add_argument('--openai-rps', type=float, default=150, help='OpenAI requests a second (default 150)')
    ap.add_argument('--estimate', action='store_true', help='show what it costs, then stop')
    ap.add_argument('--yes', action='store_true', help='do not ask before spending')
    a = ap.parse_args()
    load_env()

    src = pathlib.Path(a.csv)
    if not src.exists():
        sys.exit(f'{src} is not there. Run qualify.py first: this script reads the file it writes.')
    with open(src, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        header, raw = list(reader.fieldnames or []), list(reader)
    cols = detect_columns(header, {})
    if 'website' not in cols:
        sys.exit(f'Could not tell which column holds the website. Columns: {header}')
    if 'fit' not in header and not a.all:
        sys.exit('This file has no "fit" column yet. Run qualify.py on it first, or add --all to check every row.')
    rows = [{'host': own_site(r[cols['website']]), 'first': (r.get('fit') or '').strip().lower(), 'raw': r} for r in raw]
    todo = [r for r in rows if r['host'] and (a.all or r['first'] != 'no')]
    if a.sample and a.sample < len(todo):
        todo = [todo[i] for i in sorted(random.Random(7).sample(range(len(todo)), a.sample))]
    hosts = list(dict.fromkeys(r['host'] for r in todo))
    print(f'{src.name}: {len(rows):,} rows · {len(todo):,} to check ({len(hosts):,} different websites)'
          + ('' if a.all else ' · rows marked no stay out'))
    words = [w.strip().lower() for w in a.pages.split(',') if w.strip() and w.strip().lower() != 'none']
    print(f'About what it costs: ${len(hosts) * ABOUT_PER_SITE.get(a.model, 0.001) * (1.9 if words else 1.2):.2f} on OpenAI ({a.model})'
          + (f', and at most {-(-len(hosts) * 2 // 20)} ListMiner credits for up to two more pages of each website.\nUsually far '
             'fewer: this computer reads them for free first, and only the ones that fail go to ListMiner.' if words else '.'))
    rules = re.sub(r'<!--.*?-->', '', pathlib.Path(a.rules).read_text(), flags=re.S).strip() if pathlib.Path(a.rules).exists() else ''
    if a.estimate:
        print('Estimate only. Nothing was spent.' + ('' if rules else ' Your strict.md is still empty.'))
        return
    if not rules:
        sys.exit(f'{pathlib.Path(a.rules).name} is empty. Write what must be true, what is never a fit, and what a strong need looks '
                 'like. examples/strict_pouches.md is a finished one.')
    if not os.environ.get('OPENAI_API_KEY'):
        sys.exit('No OPENAI_API_KEY in .env.')
    if not a.yes and input('Go ahead? [y/N] ').strip().lower() not in ('y', 'yes'):
        sys.exit('Stopped. Nothing was spent.')

    out = HERE / 'out'
    out.mkdir(exist_ok=True)
    cache, stats, t0 = Cache(out / 'cache.sqlite'), collections.Counter(), time.time()
    pages, limiter, system = Pages(cache, 580, 570), Limiter(a.openai_rps, 'OpenAI'), SYSTEM.format(rules=rules)
    run_id, extra = f'{a.model}|{hash_text(system + a.pages)}', {}

    def ask(shown, told=''):
        body = {'model': a.model, 'response_format': ANSWER, 'reasoning_effort': 'low',
                'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': shown + told}]}
        if a.model.startswith('gpt-6'):
            body['prompt_cache_options'] = {'mode': 'explicit'}
        status, d = post('https://api.openai.com/v1/chat/completions', body,
                         {'Authorization': f'Bearer {os.environ["OPENAI_API_KEY"]}'}, limiter, timeout=120)
        if status in (401, 403) or 'insufficient_quota' in str(d):
            raise Stop(f'OpenAI refused the request (HTTP {status}). Check OPENAI_API_KEY and your balance.')
        if status in (400, 404):
            raise Stop(f'OpenAI did not accept the request (HTTP {status}). Is the model name "{a.model}" right? {str(d)[:300]}')
        try:
            answer = json.loads(d['choices'][0]['message']['content'])
        except Exception:
            return None
        u = d.get('usage') or {}
        stats['in'] += u.get('prompt_tokens', 0)
        stats['out'] += u.get('completion_tokens', 0)
        if answer['verdict'] == 'clear' and (len(answer['quote'].split()) < 3 or not section_with(answer['quote'], [('page', shown)])):
            if not told:
                return ask(shown, '\n\nYou said clear before, but your quote is too short or not in the text. Answer again. If it '
                                  'is still clear, copy 3 to 12 words in a row exactly as they stand in the text above.')
            answer = {**answer, 'verdict': 'probable', 'quote': '', 'why': answer['why'] + ' (No quote on the page proves it.)'}
        if answer['verdict'] == 'no':
            answer['need'] = 'none'
        return answer

    def check(host):
        hit = cache.get('second', f'{run_id}|{host}')
        if hit is not None:
            return hit
        page = pages.page(host)
        text = (page.get('content') or '').strip()
        if len(text) < 200:
            return {'verdict': 'not sure', 'need': 'none', 'quote': '', 'why': 'The website could not be read.'}
        shown = f'TITLE: {page.get("title")}\nHOMEPAGE TEXT:\n{text[:HOME_CHARS]}\n\nLINK PATHS:\n' + '\n'.join(link_paths(page, host))
        for p in extra.get(host, []):
            more = (pages.page(host + p).get('content') or '').strip()
            if len(more) >= 200:
                shown += f'\n\nPAGE {p}:\n{more[:PAGE_CHARS]}'
        answer = ask(shown)
        if answer:
            cache.put('second', f'{run_id}|{host}', answer)
        return answer

    try:
        pages.fetch(hosts)
        if words:
            extra = {h: more_pages(link_paths(pages.page(h), h), words) for h in hosts if cache.get('second', f'{run_id}|{h}') is None}
            pages.fetch([h + p for h, ps in extra.items() for p in ps], what='extra pages')
        print('\nChecking again, strictly')
        answers = dict(zip(hosts, pool(check, hosts, max(1, int(a.openai_rps * 4)), 'websites checked')))
    except Stop as e:
        sys.exit(f'\nSTOPPED: {e}\nWhat was already paid for is saved. Fix the problem and run the same command again.')
    finally:
        cache.commit()

    failed, done = 0, {id(r) for r in todo}
    for r in rows:
        x = answers.get(r['host']) if id(r) in done else None
        if x:
            r.update(verdict=x['verdict'], need=x['need'], proof=' '.join(x['quote'].split()), why=x['why'])
        elif id(r) in done:
            failed += 1
            r.update(verdict='not sure', need='none', proof='', why='The model call failed. Run the same command again to retry.')
        else:
            r.update(verdict='no' if r['first'] == 'no' else 'not sure', need='none', proof='',
                     why='Marked no by the first check.' if r['first'] == 'no' else
                         'Not checked: no website of its own to read.' if not r['host'] else 'Not in this sample.')
    keep = [h for h in header if h not in ADDED]
    stem = re.sub(r'_qualified$', '', src.stem) + ('_sample' if a.sample else '')

    def write(path, data):
        with open(path, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=keep + ADDED, extrasaction='ignore')
            w.writeheader()
            w.writerows({**r['raw'], **{k: r[k] for k in ADDED}} for r in data)
    order = lambda r: (PILES.index(r['verdict']), NEEDS.index(r['need']))
    shown_rows = [r for r in rows if id(r) in done] if a.sample else rows
    good = sorted((r for r in shown_rows if r['verdict'] in ('clear', 'probable')), key=order)
    write(out / f'{stem}_checked.csv', shown_rows)
    write(out / f'{stem}_clear_and_probable.csv', good)

    n = collections.Counter(r['verdict'] for r in rows if id(r) in done)
    print('\n    ' + ' · '.join(f'{p} {n[p]:,}' for p in PILES) + (f' · FAILED {failed} (run again to retry)' if failed else ''))
    k = collections.Counter(r['need'] for r in good)
    print(f'    Need, among clear and probable: ' + ' · '.join(f'{x} {k[x]:,}' for x in NEEDS[:3]))
    later = sum(1 for r in rows if id(r) in done and r['first'] == 'yes' and r['verdict'] not in ('clear', 'probable'))
    if later:
        print(f'    {later:,} were a yes in the first check and are not clear or probable now. Do not delete them: this check decides who')
        print('    goes first, not who goes out. Come back to them when you run out of the good ones.')
    missing = [r for r in rows if id(r) not in done and r['first'] not in ('no', 'yes', 'unclear')]
    if missing and not a.all:
        print(f'    {len(missing):,} rows have no answer from the first check. Run qualify.py on them: no row should be left without one.')
    print(f'\nWrote out/{stem}_checked.csv  ({len(shown_rows):,} rows)')
    print(f'Wrote out/{stem}_clear_and_probable.csv  ({len(good):,} rows, best first)')
    price = OPENAI_PRICE.get(a.model)
    if price:
        n = -(-pages.lm_ok // 20)
        print(f'This run: {pages.local_ok} pages read from this computer for free, {pages.lm_ok} by ListMiner '
              f'(about {n} {"credit" if n == 1 else "credits"})' + (f', {pages.pa_ok} by Parallel' if pages.pa_ok else '') + '.')
        print(f'OpenAI this run: about ${(stats["in"] * price[0] + stats["out"] * price[1]) / 1e6:.2f}. Took {time.time() - t0:.0f} seconds.')
    print('Next: python3 grade.py ' + f'out/{stem}_checked.csv --make 100   (read 100 yourself, so you know how good this is)')


if __name__ == '__main__':
    main()

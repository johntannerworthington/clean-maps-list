#!/usr/bin/env python3
"""
qualify.py: read every company's website in a Google Maps scrape and mark each one a fit, or not, for what you sell.

  1. Each website is read from this computer first, which is free. Only the ones that fail go to ListMiner.
  2. An AI model answers "is this company a fit?" from the rules you wrote in fit.md.
  3. If the homepage does not settle it, the model picks up to two more pages of the same site (services, about) and
     the script reads those and asks once more. That second answer is final.
  4. Every yes has to come with a quote from the website that proves it. The script checks the quote is really there.

usage:
  python3 qualify.py my_scrape.csv --sample 25       # try 25 rows picked at random first
  python3 qualify.py my_scrape.csv                   # the whole file

Output goes to out/<file>_qualified.csv (every row) and out/<file>_fit.csv (only the rows marked yes).
Everything paid for is saved in out/cache.sqlite, so running it again never pays twice.
Standard library only. Keys are read from .env in this folder: LISTMINER_API_KEY, OPENAI_API_KEY. PARALLEL_API_KEY is
optional: when it is there, the pages ListMiner could not read are tried once more with Parallel.
"""
import argparse, collections, concurrent.futures as cf, csv, json, os, pathlib, random, re, sqlite3, sys
import gzip, hashlib, html.parser, http.client, multiprocessing, ssl, threading, time, urllib.parse, urllib.request, uuid, zlib

HERE = pathlib.Path(__file__).resolve().parent
csv.field_size_limit(10 ** 9)

# ----------------------------------------------------------------------------------------------- columns
ALIASES = {
    'name': ['title', 'name', 'business name', 'company', 'company name', 'place name'],
    'website': ['website', 'site', 'url', 'link', 'web', 'domain', 'company website', 'web site'],
}
ADDED = ['fit', 'fit_quote', 'fit_reason', 'fit_page']


def norm_header(h):
    return re.sub(r'[^a-z0-9]+', ' ', re.sub(r'([a-z])([A-Z])', r'\1 \2', h or '').lower()).strip()


def detect_columns(header, overrides):
    """-> {field: column name in the file}, matched on the usual names for each field."""
    cols = {}
    for field, names in ALIASES.items():
        for name in names:                       # the names are in order of preference
            h = next((h for h in header if norm_header(h) == name), None)
            if h:
                cols[field] = h
                break
    cols.update(overrides)
    return cols


# ----------------------------------------------------------------------------------------------- helpers
# a "website" on a listing that is not the business's own site (the list is in not_own_site.txt)
NOT_OWN_SITE = {d for line in (HERE / 'not_own_site.txt').read_text().splitlines()
                if not line.startswith('#') for d in line.split()}
TWO_PART_TLDS = {'co.uk', 'org.uk', 'com.au', 'net.au', 'co.nz', 'com.mx', 'com.br', 'co.za', 'co.in'}


class Stop(Exception):
    """A key was refused or an account is out of credit: stop the run instead of writing wrong answers."""


def norm_site(u):
    u = (u or '').strip().lower().split('://', 1)[-1].split('/', 1)[0].split('?', 1)[0]
    return u[4:] if u.startswith('www.') else u


def norm_key(u):
    """acme.com/about for https://www.acme.com/about/ : the same page always gets the same key."""
    u = (u or '').strip().lower().split('://', 1)[-1].split('#', 1)[0]
    u = u[4:] if u.startswith('www.') else u
    return u.rstrip('/')


def root_domain(host):
    p = host.split('.')
    if len(p) >= 3 and '.'.join(p[-2:]) in TWO_PART_TLDS:
        return '.'.join(p[-3:])
    return '.'.join(p[-2:]) if len(p) >= 2 else host


def own_site(url):
    h = norm_site(url)
    return h if h and '.' in h and root_domain(h) not in NOT_OWN_SITE else ''


def norm_text(t):
    return re.sub(r'[^a-z0-9]+', ' ', (t or '').lower()).strip()


class Cache:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS kv (kind TEXT, k TEXT, json TEXT, PRIMARY KEY (kind, k))')
        self.lock, self.n = threading.Lock(), 0

    def get(self, kind, k):
        with self.lock:
            row = self.db.execute('SELECT json FROM kv WHERE kind=? AND k=?', (kind, k)).fetchone()
        return json.loads(row[0]) if row else None

    def has(self, kind, k):
        with self.lock:
            return self.db.execute('SELECT 1 FROM kv WHERE kind=? AND k=?', (kind, k)).fetchone() is not None

    def put(self, kind, k, value):
        with self.lock:
            self.db.execute('INSERT OR REPLACE INTO kv VALUES (?,?,?)', (kind, k, json.dumps(value)))
            self.n += 1
            if self.n % 50 == 0:
                self.db.commit()

    def commit(self):
        with self.lock:
            self.db.commit()


class Limiter:
    """Spaces request starts evenly at `per_second`, across every thread. Slows itself down when a service says 429, and
    speeds up again, one step every 20 quiet seconds, until it is back where it started."""
    def __init__(self, per_second, name):
        self.start = self.gap = 1.0 / per_second
        self.next, self.lock, self.name, self.slowed = 0.0, threading.Lock(), name, 0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            if self.gap > self.start and now - self.slowed > 20:
                self.slowed, self.gap = now, max(self.start, self.gap / 1.5)
            t = max(now, self.next)
            self.next = t + self.gap
        delay = t - time.monotonic()
        if delay > 0:
            time.sleep(delay)

    def slow_down(self):
        with self.lock:
            if time.monotonic() - self.slowed < 5:       # at most one cut every 5 seconds
                return
            self.slowed, self.gap = time.monotonic(), self.gap * 1.5
            print(f'\n    {self.name} says slow down: now {1 / self.gap:.0f} requests a second', flush=True)


_local = threading.local()


def post(url, body, headers, limiter, timeout=90, tries=5):
    """-> (status, parsed json or text). Each thread keeps its connection open, so there is no new handshake per call.
    Retries when throttled or on a network error."""
    u, data, status, text = urllib.parse.urlsplit(url), json.dumps(body).encode(), 0, ''
    conns = _local.__dict__.setdefault('conns', {})
    for attempt in range(tries):
        limiter.wait()
        try:
            conn = conns.get(u.netloc) or http.client.HTTPSConnection(u.netloc, timeout=timeout)
            conns[u.netloc] = conn
            conn.request('POST', u.path or '/', body=data, headers={
                'Content-Type': 'application/json', 'User-Agent': 'clean-maps-list/1.0', **headers})
            r = conn.getresponse()
            status, raw = r.status, r.read()
            if status == 200:
                return 200, json.loads(raw)
            text = raw.decode('utf8', 'replace')[:400]
            if status == 429 and 'insufficient_quota' not in text:
                limiter.slow_down()
            elif status not in (500, 502, 503, 504):
                return status, text
        except Exception as e:
            conns.pop(u.netloc, None)                    # the connection went stale: open a new one next time
            status, text = 0, f'{type(e).__name__}: {e}'
        time.sleep(min(30, 2 ** attempt + random.random()))
    return status, text


def pool(fn, items, workers, label):
    """Run fn over items with a few at a time and a progress line. A Stop from any of them ends the run."""
    out, t0 = [], time.time()
    ex = cf.ThreadPoolExecutor(workers)
    try:
        for i, res in enumerate(ex.map(fn, items), 1):
            out.append(res)
            if label and (i % 100 == 0 or i == len(items)):
                print(f'    {label}: {i}/{len(items)}  ({time.time() - t0:.0f}s)', end='\r', flush=True)
    except BaseException:                       # a Stop, or Ctrl-C: do not start the tasks still waiting in line
        ex.shutdown(wait=True, cancel_futures=True)
        raise
    ex.shutdown(wait=True)
    if items and label:
        print()
    return out


# ----------------------------------------------------------------------------------------------- local
# The free first try: a plain request for the homepage from this computer, HTML turned into text and links.
# A site goes on to ListMiner when the request fails or is refused, the page is not HTML, it has almost no text
# (a site drawn by JavaScript), or it is a "checking your browser" page.
UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/130.0.0.0 Safari/537.36')
MIN_TEXT = 250
SKIP_TAGS = {'script', 'style', 'noscript', 'svg', 'template', 'iframe'}
BLOCK_TAGS = {'p', 'div', 'br', 'li', 'ul', 'ol', 'tr', 'td', 'th', 'table', 'section', 'article', 'header', 'footer',
              'nav', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'form', 'option', 'button', 'a', 'main', 'aside', 'dd', 'dt'}
WALL = re.compile(r"just a moment|checking your browser|attention required|verify you are (a )?human|"
                  r"enable javascript|javascript is (required|disabled)|requires javascript|access denied|"
                  r"are you a robot|captcha|request blocked|unusual traffic|ddos protection|"
                  r"please wait while|pardon our interruption|403 forbidden|site can.?t be reached", re.I)


class _Text(html.parser.HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.skip, self.in_title = base, 0, False
        self.title, self.parts, self.links, self.meta = [], [], [], ''

    def handle_starttag(self, tag, attrs):
        if tag == 'title':
            self.in_title = True
            return
        a = dict(attrs)
        if tag == 'meta' and (a.get('name') or a.get('property') or '').lower() in ('description', 'og:description'):
            self.meta = self.meta or (a.get('content') or '')
        if tag in SKIP_TAGS:
            self.skip += 1
            return
        if tag == 'a':
            href = (a.get('href') or '').strip()
            if href and not href.lower().startswith(('#', 'javascript:', 'mailto:', 'tel:', 'sms:', 'data:')):
                try:
                    self.links.append(urllib.parse.urljoin(self.base, href))
                except ValueError:
                    pass
        if tag == 'img' and a.get('alt') and not self.skip:
            self.parts.append(' ' + a['alt'] + ' ')
        if tag in BLOCK_TAGS:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False
        elif tag in SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK_TAGS:
            self.parts.append('\n')

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        elif not self.skip:
            self.parts.append(data)


def parse_html(text, base):
    p = _Text(base)
    try:
        p.feed(text[:1_500_000])
        p.close()
    except Exception:
        pass
    body = re.sub(r'[ \t\r\f\v]+', ' ', ''.join(p.parts).replace('\xa0', ' '))
    body = re.sub(r' ?\n[ \n]*', '\n', body).strip()
    if p.meta:
        body = p.meta.strip() + '\n' + body
    return {'title': re.sub(r'\s+', ' ', ''.join(p.title)).strip(), 'links': list(dict.fromkeys(p.links))[:300],
            'content': body[:20000], 'src': 'local', 'host': norm_site(base)}


def fetch_local_one(key, timeout=8):
    """key is a host ("acme.com") for a homepage, or host and path ("acme.com/services") for another page.
    -> (page, None) when this computer could read it, else (None, why)."""
    host, _, path = key.partition('/')
    path = '/' + path
    strict = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    loose_ctx = ssl.create_default_context()
    loose_ctx.check_hostname, loose_ctx.verify_mode = False, ssl.CERT_NONE
    loose = urllib.request.build_opener(urllib.request.HTTPSHandler(context=loose_ctx))
    urls = [f'https://{host}{path}', f'https://www.{host}{path}', f'http://{host}{path}']
    if host.count('.') > 1:
        urls.remove(f'https://www.{host}{path}')                    # already a subdomain
    why = 'error'
    unverified = False
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.9', 'Accept-Encoding': 'gzip, deflate'})
            try:
                resp = strict.open(req, timeout=timeout)         # certificates are checked
            except urllib.error.URLError as e:
                if 'CERTIFICATE_VERIFY_FAILED' not in str(e):
                    raise
                resp = loose.open(req, timeout=timeout)          # small sites often have a broken certificate: read it anyway
                unverified = True
            with resp as r:
                if 'html' not in (r.headers.get('Content-Type') or 'html').lower():
                    why = 'not a web page'
                    continue
                raw = r.read(3_000_000)
                enc = (r.headers.get('Content-Encoding') or '').lower()
                if enc == 'gzip':
                    raw = zlib.decompressobj(31).decompress(raw, 5_000_000)      # capped, so a zip bomb cannot fill memory
                elif enc == 'deflate':
                    raw = zlib.decompressobj().decompress(raw)
                elif enc:
                    why = 'unreadable encoding'
                    continue
                page = parse_html(raw.decode(r.headers.get_content_charset() or 'utf-8', errors='replace'), r.geturl())
                if unverified:
                    page['unverified'] = True
        except urllib.error.HTTPError as e:
            why = f'refused ({e.code})'
            if e.code in (403, 429, 503):
                break                                               # a bot wall: other spellings will not help
            continue
        except zlib.error:
            why = 'unreadable page'
            continue
        except Exception as e:
            msg = str(e).lower()
            if 'nodename nor servname' in msg or 'name or service not known' in msg or 'getaddrinfo' in msg:
                if url.startswith('https://www.') or host.count('.') > 1:
                    return None, 'no such website'                  # the name does not exist: stop trying
                why = 'no such website'
                continue
            why = 'timed out' if 'timed out' in msg else 'could not connect'
            continue
        if len(page['content']) < MIN_TEXT:
            return None, 'almost no text (needs a browser)'
        if len(page['content']) < 2500 and WALL.search(page['title'] + ' ' + page['content']):
            return None, 'bot check page'
        return page, None
    return None, why


def _local_chunk(hosts):
    """Runs in its own process, because turning HTML into text is the slow part and one process can only do so much."""
    import warnings
    warnings.simplefilter('ignore')
    with cf.ThreadPoolExecutor(60) as ex:
        return list(zip(hosts, ex.map(fetch_local_one, hosts)))


def fetch_local(hosts, save, label):
    """Read hosts from this computer, a few processes at a time. save(host, page) is called for each good page.
    -> (set of hosts read, Counter of why the others failed)."""
    ok, why, done, t0 = set(), collections.Counter(), 0, time.time()
    chunks = [hosts[i:i + 120] for i in range(0, len(hosts), 120)]
    workers = max(1, min(8, (os.cpu_count() or 4), len(chunks)))
    with cf.ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context('spawn')) as ex:
        for fut in cf.as_completed([ex.submit(_local_chunk, c) for c in chunks]):
            try:
                res = fut.result()
            except Exception as e:                                  # a crashed batch just goes on to ListMiner
                why[f'batch failed ({type(e).__name__})'] += 1
                continue
            for h, (page, reason) in res:
                if page:
                    save(h, page)
                    ok.add(h)
                else:
                    why[reason] += 1
            done += len(res)
            if label:
                print(f'    {label}: {done}/{len(hosts)}  ({time.time() - t0:.0f}s)', end='\r', flush=True)
    if label and hosts:
        print()
    return ok, why


# ----------------------------------------------------------------------------------------------- the paid readers
LISTMINER = 'https://api.prod.cold-email.softwaredoes.com/api/v1/html'


class Pages:
    """Website text, saved by host. This computer first (free), then ListMiner, then Parallel if there is a key for it."""
    def __init__(self, cache, listminer_rpm, parallel_rpm, local=True):
        self.cache, self.local = cache, local
        self.local_ok, self.lm_ok, self.pa_ok, self.unread = 0, 0, 0, 0
        self.lm_why = collections.Counter()
        self.lm_key, self.lm_limiter = os.environ.get('LISTMINER_API_KEY', ''), Limiter(listminer_rpm / 60, 'ListMiner')
        self.pa_key, self.pa_limiter = os.environ.get('PARALLEL_API_KEY', ''), Limiter(parallel_rpm / 60, 'Parallel')

    def page(self, host):
        return self.cache.get('page', host) or {}

    def fetch(self, hosts, what='websites', skip_local=()):
        """Make sure every page is in the cache. A page is a host ("acme.com") or a host and path ("acme.com/about").
        Read one afterwards with page(key). Keys in skip_local go straight to the paid readers."""
        hosts = list(dict.fromkeys(h for h in hosts if h))
        todo = [h for h in hosts if not self.cache.has('page', h)]
        first = [h for h in todo if h not in skip_local]
        if first and self.local:                 # free first: read it from this computer
            ok, why = fetch_local(first, lambda h, page: self.cache.put('page', h, page), f'{what} read from this computer')
            self.cache.commit()
            self.local_ok += len(ok)
            todo = [h for h in todo if h not in ok]
            print(f'    {len(ok)} read for free · {len(todo)} could not be read from here'
                  + (f' ({", ".join(f"{k}: {n}" for k, n in why.most_common(4))})' if why else ''))
        if todo and self.lm_key:
            todo = self.listminer(todo, what)
        if todo and self.pa_key:
            todo = self.parallel(todo, what)
        self.unread += len(todo)

    def listminer(self, todo, what):
        """One call per page, up to 50 at once. A page that fails is free. -> the pages it could not read"""
        def one(h):
            status, d = post(LISTMINER, {'url': f'https://{h}', 'formats': ['html']},
                             {'X-API-Key': self.lm_key, 'Idempotency-Key': str(uuid.uuid4())},     # a retry is never paid twice
                             self.lm_limiter, timeout=90, tries=5)
            if status in (401, 403):
                raise Stop(f'ListMiner did not accept the key (HTTP {status}). Check LISTMINER_API_KEY in .env.')
            if status == 402:
                raise Stop('Your ListMiner credits are used up. Buy more in your account at listminer.com and run the '
                           'same command again.')
            if status == 422:
                raise Stop(f'ListMiner did not accept the request: {d}')
            if status != 200:                                       # busy, or the connection broke: the next run tries again
                self.lm_why['no answer'] += 1
                return h
            if d.get('status') != 'success':
                error = d.get('error') or {}
                self.lm_why[(error.get('code') or 'failed').replace('_', ' ')] += 1
                if not error.get('retryable'):                      # it will never work: remember that
                    self.cache.put('page', h, {'title': '', 'links': [], 'content': '', 'src': 'listminer',
                                               'why': error.get('code') or 'failed'})
                return h
            page = {**parse_html(d.get('html') or '', d.get('final_url') or f'https://{h}'), 'src': 'listminer'}
            self.cache.put('page', h, page)
            if len(page['content']) < MIN_TEXT:
                self.lm_why['almost no text'] += 1
                return h
            self.lm_ok += 1
            return None
        left = [h for h in pool(one, todo, 45, f'{what} read by ListMiner') if h]
        self.cache.commit()
        print(f'    {len(todo) - len(left)} read by ListMiner · {len(left)} not'
              + (f' ({", ".join(f"{k}: {n}" for k, n in self.lm_why.most_common(4))})' if left else ''))
        return left

    def parallel(self, todo, what):
        """20 pages per call. -> the pages it could not read"""
        def batch(hs):
            status, d = post('https://api.parallel.ai/v1/extract', {
                'urls': [f'https://{h}' for h in hs],
                'advanced_settings': {'full_content': {'max_chars_per_result': 20000}, 'links': True,
                                      'fetch_policy': {'timeout_seconds': 20}}},
                {'x-api-key': self.pa_key}, self.pa_limiter, timeout=180, tries=4)
            if status in (401, 402, 403):
                raise Stop(f'Parallel refused the request (HTTP {status}). 402 means the balance is empty.')
            if status == 422:
                raise Stop(f'Parallel did not accept the request: {d}')
            if status != 200:
                return hs                       # the next run tries again
            results = d.get('results') or []
            got = {norm_key(x.get('url', '')): x for x in results}
            by_host = {norm_site(x.get('url', '')): x for x in results}     # a homepage that redirected to /home
            left = []
            for h in hs:
                x = got.get(norm_key(h)) or ({} if '/' in h else by_host.get(h)) or {}
                content = x.get('full_content') or '\n'.join(x.get('excerpts') or [])
                self.cache.put('page', h, {'title': x.get('title') or '', 'links': (x.get('links') or [])[:300],
                                           'content': content, 'src': 'parallel'})
                if len(content) < 200:
                    left.append(h)
            self.pa_ok += len(hs) - len(left)
            return left
        parts = [todo[i:i + 20] for i in range(0, len(todo), 20)]
        left = [h for hs in pool(batch, parts, 120, f'{what} read by Parallel, in batches of 20') for h in hs]
        self.cache.commit()
        print(f'    {len(todo) - len(left)} read by Parallel · {len(left)} not')
        return left


# ----------------------------------------------------------------------------------------------- fit
# First look: the homepage. The model answers yes, no or unclear, and when the homepage does not settle it,
# it also names up to two other pages of the same site worth reading.
# Second look (only for those sites): the homepage plus those pages. That answer is final.
FIT_PROPS = {'fit': {'type': 'string', 'enum': ['yes', 'no', 'unclear']}, 'quote': {'type': 'string'},
             'reason': {'type': 'string'}}


def hash_text(t):
    return hashlib.sha1(t.encode()).hexdigest()[:10]


def schema(name, props):
    return {'type': 'json_schema', 'json_schema': {'name': name, 'strict': True, 'schema': {
        'type': 'object', 'additionalProperties': False, 'required': list(props), 'properties': props}}}


FIRST_SCHEMA = schema('fit', {**FIT_PROPS, 'more_pages': {'type': 'array', 'items': {'type': 'string'}}})
FINAL_SCHEMA = schema('fit_final', FIT_PROPS)

FIT_SYSTEM = """You read one company's website and decide whether the company is a fit, using only the rules below.

RULES FOR A FIT (written by the person building the list):
{rules}

How to answer:
- Judge only from the text and LINK PATHS you are given. Do not use anything you know from elsewhere.
- fit = "yes" only when the text clearly shows it. Then `quote` must be an exact short quote (3 to 12 words) copied
  from the text or link paths. The quote itself must name the thing the rules ask for: someone reading only
  the quote and the rules should agree it is a fit. A quote about a neighboring service does not count. If you
  cannot quote it, the answer is not "yes".
- Work the company says it subcontracts, or sends to someone else, is not work it does.
- Check every "Not a fit" rule before answering yes. If one applies, the answer is "no".
- fit = "no" when the text clearly shows the company is something else, or the rules exclude it. Quote what shows that if you can.
- fit = "unclear" when the text is empty, or does not say enough either way. Leave `quote` empty.
- A parked, for-sale or placeholder page (a domain registrar or host page, "coming soon") says nothing about the
  company, so it is always "unclear", never "no".
- reason: one short sentence, in plain words.
{ending}"""

FIRST_ENDING = """- You are looking at the HOMEPAGE. Some homepages do not say what the company does. If the rules count a kind of
  company only when its website says it offers something, and the homepage does not settle that, answer "unclear"
  and fill `more_pages`. Do this only when a page you can see in LINK PATHS would probably settle it.
- more_pages: up to 2 paths copied exactly from LINK PATHS, the pages most likely to list the company's services
  (services, what we do, about). Never contact, blog, privacy, careers or login pages.
  Leave it empty when fit is "yes" or "no", and when no link looks useful."""

FINAL_ENDING = """- You are given the HOMEPAGE and up to two more pages of the same site. This is the final answer, so use "unclear"
  only if all of it together still does not say. The quote may come from any of the pages.
- A yes needs words showing the company itself offers the thing, as a service. A warranty, a story about one past
  job, a word in a list of things the customer's building has, a leak or a fixture mentioned in passing, or a service
  that is only close to it is not enough. The quote must say the company itself does the work."""

# pages we never send a site to, even if the model asks
SKIP_PAGE = re.compile(r'contact|blog|news|privacy|career|login|log-in|signin|sign-in|terms|cookie|cart|checkout|'
                       r'sitemap|wp-|feed|\.(jpe?g|png|gif|webp|svg|pdf|zip|docx?|xlsx?|mp4|css|js)(\?|$)', re.I)
HOME_CHARS = 9000          # how much of the homepage the model reads
PAGE_CHARS = 6000          # how much of each extra page the model reads
MAX_EXTRA = 2              # extra pages per site, at most
MODEL = 'gpt-6-luna'       # OpenAI switched off the model this folder used before (gpt-5-mini) on 11 December 2026
OPENAI_PRICE = {'gpt-6-luna': (0.10, 0.50), 'gpt-6.1-terra': (1.00, 5.00)}    # dollars per million tokens: in, out (December 2026)
ABOUT_PER_SITE = {'gpt-6-luna': 0.0003, 'gpt-6.1-terra': 0.003}               # dollars, second looks included


def link_paths(page, host):
    """The same-site pages this page links to, as paths, in the order the page lists them."""
    out = []
    for l in page.get('links') or []:
        if norm_site(l) not in (host, page.get('host') or host):      # same site only (also where the homepage redirected)
            continue
        p = re.sub(r'^https?://[^/]+', '', l.split('#', 1)[0]).rstrip('/')
        if p and p not in out and not SKIP_PAGE.search(p):
            out.append(p)
    return out[:80]


def section_with(quote, sections):
    """Which page a quote came from: '/' for the homepage, else the path. '' when it is on none of them."""
    q = norm_text(quote)
    if q:
        for label, text in sections:
            if f' {q} ' in ' ' + norm_text(text) + ' ':
                return label
    return ''


def step_fit(rows, pages, cache, rules, model, per_second, second_look=True, max_chars=HOME_CHARS):
    have = [r for r in rows if own_site(r['website'])]
    hosts = list(dict.fromkeys(own_site(r['website']) for r in have))
    print('\nReading the websites')
    pages.fetch(hosts)
    limiter = Limiter(per_second, 'OpenAI')
    key, stats = os.environ.get('OPENAI_API_KEY', ''), collections.Counter()
    first_sys = FIT_SYSTEM.format(rules=rules.strip(), ending=FIRST_ENDING)
    final_sys = FIT_SYSTEM.format(rules=rules.strip(), ending=FINAL_ENDING)
    first_id, final_id = f'{model}|{hash_text(first_sys)}', f'{model}|{hash_text(final_sys)}'

    def ask(system, shown, response_format, told=''):
        body = {'model': model, 'response_format': response_format,
                'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': shown + told}]}
        if model.startswith(('gpt-5', 'gpt-6', 'o1', 'o3', 'o4')):
            body['reasoning_effort'] = 'low'
        if model.startswith('gpt-6'):            # do not pay extra to have OpenAI keep every website's text for 30 minutes
            body['prompt_cache_options'] = {'mode': 'explicit'}
        status, d = post('https://api.openai.com/v1/chat/completions', body, {'Authorization': f'Bearer {key}'},
                         limiter, timeout=120)
        if status in (401, 403) or 'insufficient_quota' in str(d):
            raise Stop(f'OpenAI refused the request (HTTP {status}). Check OPENAI_API_KEY and your balance.')
        if status in (400, 404):
            raise Stop(f'OpenAI did not accept the request (HTTP {status}). Is the model name "{model}" right? {str(d)[:300]}')
        try:
            out = json.loads(d['choices'][0]['message']['content'])
        except Exception:
            stats['failed'] += 1
            return None                          # not cached, so the next run tries again
        u = d.get('usage') or {}
        stats['tokens_in'] += u.get('prompt_tokens', 0)
        stats['tokens_out'] += u.get('completion_tokens', 0)
        stats['calls'] += 1
        if out['fit'] == 'yes':
            wrong = ('is too short to prove it' if len((out.get('quote') or '').split()) < 3 else
                     'is not on the page' if not section_with(out['quote'], [('on the page', shown)]) else '')
            if wrong and not told:               # a yes with a bad quote gets one more chance, and hears what was wrong
                stats['asked_again'] += 1
                return ask(system, shown, response_format, told=f'\n\nYou said yes before, but your quote {wrong}. Answer '
                           'again. If it is still a yes, copy 3 to 12 words in a row exactly as they stand in the text above.')
            if wrong:
                out = {**out, 'fit': 'unclear', 'quote': '', 'reason': f'The model said yes but its quote {wrong}.'}
        return out

    def first(h):
        hit = cache.get('fit', f'{first_id}|{h}')
        if hit is not None:
            return hit
        page = pages.page(h)
        if len((page.get('content') or '').strip()) < 200:      # nobody could read it
            return {'fit': 'unclear', 'quote': '', 'reason': 'The website could not be read.', 'more_pages': []}
        paths = link_paths(page, h)
        shown = f"TITLE: {page.get('title')}\nHOMEPAGE TEXT:\n{page['content'][:max_chars]}\n\nLINK PATHS:\n" + '\n'.join(paths)
        out = ask(first_sys, shown, FIRST_SCHEMA)
        if out is None:
            return None
        # keep only paths that were really on the page (and not off limits), once each, and only when the answer is not settled
        wanted = [p for p in out.get('more_pages') or [] if p in paths][:MAX_EXTRA]
        out['more_pages'] = [] if out['fit'] != 'unclear' else list(dict.fromkeys(wanted))
        out['page'] = '/' if section_with(out.get('quote'), [('/', page['content']), ('/', ' '.join(paths))]) else ''
        cache.put('fit', f'{first_id}|{h}', out)
        return out
    print('Judging each homepage against your rules')
    answers = dict(zip(hosts, pool(first, hosts, max(1, int(per_second * 4)), 'websites judged')))
    cache.commit()

    # ---- second look: only the sites the first answer could not settle
    again = {h: a['more_pages'] for h, a in answers.items() if a and a['fit'] == 'unclear' and a.get('more_pages')}
    stats['needed'] = len(again) if second_look else 0
    if second_look and again:
        print(f'\n{len(again)} websites need a second look ({sum(map(len, again.values()))} more pages to read)')
        keys = {h + p: h for h, ps in again.items() for p in ps}
        before = (pages.local_ok, pages.lm_ok + pages.pa_ok)
        pages.fetch(list(keys), what='extra pages',
                    skip_local={k for k, h in keys.items() if pages.page(h).get('src') != 'local'})
        stats['extra_local'], stats['extra_paid'] = pages.local_ok - before[0], pages.lm_ok + pages.pa_ok - before[1]

        def second(h):
            ps = again[h]
            home = pages.page(h)
            extra = [(p, pages.page(h + p)) for p in ps]
            extra = [(p, x) for p, x in extra if len((x.get('content') or '').strip()) >= 200]
            first_ans = answers[h]
            if not extra:                                       # nothing more could be read: the first answer stands
                stats['no_extra_text'] += 1
                return {**first_ans, 'reason': first_ans['reason'] + ' (The other pages could not be read.)'}
            ck = f'{final_id}|{h}|{"|".join(p for p, _ in extra)}'
            hit = cache.get('fit2', ck)
            if hit is not None:
                return hit
            paths = link_paths(home, h)
            shown = (f"TITLE: {home.get('title')}\nHOMEPAGE TEXT:\n{home['content'][:HOME_CHARS]}\n\nLINK PATHS:\n" + '\n'.join(paths)
                     + ''.join(f"\n\nEXTRA PAGE {p}:\n{x['content'][:PAGE_CHARS]}" for p, x in extra))
            out = ask(final_sys, shown, FINAL_SCHEMA)
            if out is None:
                return None
            out['more_pages'] = []
            out['page'] = section_with(out.get('quote'), [('/', home['content'] + ' '.join(paths))] + [(p, x['content']) for p, x in extra])
            cache.put('fit2', ck, out)
            return out
        print('Judging again with the extra pages')
        final = dict(zip(again, pool(second, list(again), max(1, int(per_second * 4)), 'websites judged again')))
        cache.commit()
        for h, a in final.items():
            if a:
                answers[h] = a
                stats['changed'] += a['fit'] != 'unclear'
                stats[f'now_{a["fit"]}'] += 1
    for r in rows:
        a = answers.get(own_site(r['website']))
        if not own_site(r['website']):
            r['fit'] = 'unclear'
            r['fit_reason'] = ('No website to read.' if not r['website'] else
                               "The website is a Facebook, directory or page-builder address, not the company's own site. Skipped.")
        elif a:
            r['fit'], r['fit_quote'], r['fit_reason'] = a['fit'], ' '.join(a['quote'].split()), a['reason']
            r['fit_page'] = a.get('page', '') if a['quote'] else ''
        else:                                    # the model call failed: never leave a blank answer
            r['fit'], r['fit_reason'] = 'unclear', 'The model call failed. Run the same command again to retry.'
            stats['failed_rows'] += 1
    c = collections.Counter(r['fit'] for r in rows)
    print(f'    yes {c["yes"]} · no {c["no"]} · unclear {c["unclear"]}' + (f' · FAILED {stats["failed_rows"]} rows (run again to retry them)' if stats['failed_rows'] else ''))
    return stats


# ----------------------------------------------------------------------------------------------- main
def load_env():
    f = HERE / '.env'
    if f.exists():
        for line in f.read_text().splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('csv', help='your Google Maps scrape')
    ap.add_argument('--limit', type=int, default=0, help='only the first N rows')
    ap.add_argument('--sample', type=int, default=0,
                    help='N rows picked at random (always the same ones), so the try is not just the top of the file')
    ap.add_argument('--fit', default=str(HERE / 'fit.md'), help='the file that says what a good fit is')
    ap.add_argument('--model', default=MODEL)
    ap.add_argument('--col', action='append', default=[], metavar='FIELD=COLUMN',
                    help='tell it a column by hand, for example --col website="Company URL"')
    ap.add_argument('--listminer-rpm', type=float, default=580, help='ListMiner calls a minute, one page each (default 580)')
    ap.add_argument('--parallel-rpm', type=float, default=570, help='Parallel calls a minute, 20 pages each (default 570)')
    ap.add_argument('--openai-rps', type=float, default=150, help='OpenAI requests a second (default 150)')
    ap.add_argument('--no-local', action='store_true', help='read every website with ListMiner, never from this computer')
    ap.add_argument('--no-second-look', action='store_true',
                    help='judge the homepage only; never read a second page (to see what the second look adds)')
    ap.add_argument('--yes', action='store_true', help='do not ask before spending')
    ap.add_argument('--estimate', action='store_true', help='show the columns found and the most it can cost, then stop')
    a = ap.parse_args()
    if min(a.openai_rps, a.listminer_rpm, a.parallel_rpm) <= 0:
        sys.exit('--openai-rps, --listminer-rpm and --parallel-rpm must be more than 0.')
    load_env()

    src = pathlib.Path(a.csv)
    with open(src, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        header, raw = list(reader.fieldnames or []), list(reader)
    if a.sample and a.sample < len(raw):
        raw = [raw[i] for i in sorted(random.Random(7).sample(range(len(raw)), a.sample))]
    elif a.limit:
        raw = raw[:a.limit]
    cols = detect_columns(header, dict(c.split('=', 1) for c in a.col))
    if 'website' not in cols:
        sys.exit(f'Could not tell which column holds the website. Columns: {header}\n'
                 f'Tell it with: --col website="Your Column"')
    rows = [dict(website=(x.get(cols['website']) or '').strip(), fit='', fit_quote='', fit_reason='', fit_page='', _raw=x) for x in raw]
    sites = {own_site(r['website']) for r in rows} - {''}
    no_site = sum(1 for r in rows if not own_site(r['website']))
    empty_site = sum(1 for r in rows if not r['website'])
    print(f'{src.name}: {len(rows)} rows · website column = "{cols["website"]}"')
    print(f'{len(rows) - no_site} rows have a website to read ({len(sites)} different sites)')
    print(f'{empty_site} rows have no website in the file · {no_site - empty_site} rows have a Facebook, directory or '
          f'page-builder address instead, which is not the company\'s own site')

    readers = [k for k in ('LISTMINER_API_KEY', 'PARALLEL_API_KEY') if os.environ.get(k)]
    lacking = ([] if readers else ['LISTMINER_API_KEY']) + ([] if os.environ.get('OPENAI_API_KEY') else ['OPENAI_API_KEY'])
    print(f'\nAbout what this run costs (anything already in the cache is free):\n'
          f'  ListMiner: at most {-(-len(sites) // 20)} credits, 1 for every 20 pages; usually far fewer, because most websites\n'
          f'  are read from this computer for free first. A new account comes with free credits.\n'
          f'  OpenAI ({a.model}): about ${len(sites) * ABOUT_PER_SITE.get(a.model, 0.001):.2f}, from what a site cost in our own runs.')
    if not a.no_second_look:
        print('  A site the homepage does not settle gets up to 2 more pages read and one more OpenAI question.\n'
              '  That is a small share of the sites, so it adds a little to both costs.\n'
              '  This is an estimate, not a limit. The summary at the end shows what was really spent.')
    if a.estimate:
        if lacking:
            print('\nKeys still missing in .env: ' + ', '.join(lacking))
        sys.exit(0)
    rules = re.sub(r'<!--.*?-->', '', pathlib.Path(a.fit).read_text(), flags=re.S).strip()
    if not rules:
        sys.exit(f'{a.fit} is empty. Write what a good fit is for your business, in plain words.')
    if lacking:
        sys.exit('Missing in .env: ' + ', '.join(lacking) + '. Copy .env.example to .env and paste your keys in.')
    if not a.yes:
        try:
            ok = input('Go ahead? [y/N] ').strip().lower() in ('y', 'yes')
        except EOFError:
            ok = False
        if not ok:
            sys.exit('Stopped. Nothing was spent. (Add --yes to skip this question.)')

    out = HERE / 'out'
    out.mkdir(exist_ok=True)
    cache = Cache(out / 'cache.sqlite')
    pages = Pages(cache, a.listminer_rpm, a.parallel_rpm, local=not a.no_local)
    t0, stats = time.time(), None
    try:
        stats = step_fit(rows, pages, cache, rules, a.model, a.openai_rps, second_look=not a.no_second_look)
    except Stop as e:
        sys.exit(f'\nSTOPPED: {e}\nWhat was already paid for is saved. Fix the problem and run the same command again.')
    finally:
        cache.commit()                           # on a Stop, on Ctrl-C, and on a normal finish

    def write(path, data):
        with open(path, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=header + ADDED, extrasaction='ignore')
            w.writeheader()
            for r in data:
                w.writerow({**r['_raw'], **{k: r[k] for k in ADDED}})
    everything, yes = out / f'{src.stem}_qualified.csv', [r for r in rows if r['fit'] == 'yes']
    write(everything, rows)
    write(out / f'{src.stem}_fit.csv', yes)
    print(f'\nWrote {everything}  ({len(rows)} rows)')
    print(f'Wrote {out / (src.stem + "_fit.csv")}  ({len(yes)} rows marked yes)')
    shared = collections.Counter(root_domain(own_site(r['website'])) for r in rows if own_site(r['website']))
    shared = [(d, n) for d, n in shared.most_common(15) if n >= 5]
    if shared:
        print('\nWebsites shared by 5 or more rows. Look at these: a chain, a directory, or a lead-gen site:')
        print('  ' + ', '.join(f'{d} ({n})' for d, n in shared))
    print(f'\nThis run: {pages.local_ok} pages read from this computer for free, {pages.lm_ok} by ListMiner '
          f'(about {-(-pages.lm_ok // 20)} credit{"" if 0 < pages.lm_ok <= 20 else "s"})' + (f', {pages.pa_ok} by Parallel' if pages.pa_ok else '')
          + (f'. {pages.unread} could not be read' if pages.unread else '') + '.')
    if a.no_second_look:
        print('Second look: switched off (--no-second-look).')
    else:
        n = stats['needed']
        print(f'Second look: {n} websites needed one'
              + (f'; {stats["changed"]} of them changed from unclear ({stats["now_yes"]} to yes, {stats["now_no"]} to no)'
                 f', {stats["extra_local"]} extra pages read for free, {stats["extra_paid"]} not'
                 + (f', {stats["no_extra_text"]} had no readable extra page' if stats['no_extra_text'] else '') if n else '') + '.')
    price = OPENAI_PRICE.get(a.model)
    if price:
        print(f'OpenAI this run: {stats["calls"]} questions, about ${(stats["tokens_in"] * price[0] + stats["tokens_out"] * price[1]) / 1e6:.2f}'
              f' ({stats["tokens_in"]:,} tokens in, {stats["tokens_out"]:,} out). Took {time.time() - t0:.0f} seconds.')


if __name__ == '__main__':
    main()

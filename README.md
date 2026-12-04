# Qualify a Google Maps list

A Google Maps scrape gives you every company that showed up for your search. A lot of them are not the kind of company
you wanted. Search "ac repair" and you get heating and air companies, and you also get every car shop that fixes air
conditioning in cars.

This reads every company's website and marks each one a fit, or not, for what you sell. You open this folder in
Claude Code, tell it which file to check, and it does the rest.

## How it works

Every company goes through the same steps, in this order:

1. **Load the website.** Your own computer asks for the homepage and pulls the text and the links out. This is free.
   On our runs it worked for 60 to 76 in 100 websites. The rest (sites that did not answer a script, sites drawn by JavaScript)
   go to [Parallel](https://parallel.ai), whose docs say it turns any public URL, JavaScript pages included, into
   text. That costs $1 per 1,000 pages. Only the home page is read first; the web address path in your file
   (`acme.com/houston`) is not used, so a company with many locations is judged from its main site.
2. **Ask the model about the homepage.** An AI model reads the text and the site's links and answers: yes, no or
   unclear. You write what a fit is, in plain words, in `fit.md`.
3. **A clear answer is final.** A yes needs a quote from the website, and the script checks that the quote is really
   on the page. No quote, no yes. A clear no stops here too.
4. **Unclear? Take a second look.** When the homepage does not say what the company does, the model also picks up to
   two more pages of the same site from the site's own links: services, what we do, about. It never picks contact,
   blog, privacy, careers or login pages.
5. **Read those pages** the same way: your computer first, Parallel if that fails.
6. **Ask once more** with the homepage and the extra pages together. This answer is final. The quote can come from any
   page that was read, and the `fit_page` column says which one.

Only sites the homepage could not settle get a second look, and never more than two extra pages. The summary tells you
how many sites needed one and how many of those got an answer.

Your file needs a website for each company. A row with no website, or with only a Facebook or Yelp page, comes back
"unclear", because there is nothing to read. (Google Sites and netlify.app pages are read: small companies use them
as their real site.) Pages are checked for a valid certificate first; a site with a broken one is still read, because
many small sites have one, which is a trade-off you can change in `fetch_local_one`.

**Where your data goes.** The text of each website is sent to OpenAI, and the sites your computer could not read are
sent to Parallel, using your keys and your balance. You are responsible for following each website's rules and
Google's terms when you use a list like this.

## How to use it (with Claude Code)

1. Open this folder in Claude Code.
2. Put your scrape (a CSV) in the folder, or have its location ready.
3. Type something like:

   > Qualify my list. The file is hvac_houston.csv. I sell a call-answering service to heating and air conditioning companies.

Claude Code then walks you through it:

- **Keys.** The first time, it asks for two keys and saves them for you: Parallel (https://parallel.ai) and OpenAI
  (https://platform.openai.com).
- **What a fit is.** If you already said it ("check if these are plumbing companies or offer plumbing services"),
  it writes that into `fit.md` in plain words and shows it to you. If not, it asks what you sell and who is a good
  fit. Read it and correct it. This file is the whole brain of the check.
- **The cost.** It tells you how many websites there are and about what the run costs, before spending anything, and waits for your yes.
- **A 25-row try.** It checks 25 random rows and shows you some yes and no rows with their quotes and reasons. If the answers
  look wrong, tell it what is wrong and it fixes the rules.
- **The whole file.** Then it runs everything and tells you where your list is.

After that you can just talk to it: "why was this one a no?", "be stricter about plumbers", "only keep the ones with
more than ten reviews".

## Or run it yourself

You need Python 3.9 or newer (we tested on 3.14). Nothing to install. Copy `.env.example` to `.env`, paste the two keys in, edit `fit.md`, then:

```bash
python3 qualify.py my_scrape.csv --sample 25       # try 25 rows picked at random first
python3 qualify.py my_scrape.csv                   # the whole file
```

It shows about what the run will cost and asks before it spends anything. There is a sample to try it on in
`examples/sample_scrape.csv`.

Options:

```
--sample 25                     25 rows picked at random (the same 25 every time)
--limit 25                      only the first 25 rows
--estimate                      show the website count and about what it costs, then stop
--fit examples/fit_hvac.md      use a different rules file (there is an HVAC example and a plumbing example)
--no-second-look                judge the homepage only, never read a second page (to see what the second look adds)
--col website="Company URL"     tell it the website column by hand, if it cannot find it
--model gpt-5-mini              the OpenAI model that reads the websites
--no-local                      read every website with Parallel, never from your own computer
--yes                           do not ask before spending
--parallel-rpm 570              Parallel calls a minute (20 websites each)
--openai-rps 150                OpenAI requests a second (look up your own limit and set this to it)
```

## Your file

Any CSV with a header row and a website column. It finds the column when it is named website, site, url, link or
domain. If yours is named something else, add `--col website="Your Column"`. Every other column is left exactly as it is.

## What you get

`out/<your file>_qualified.csv` has every row and every column you started with, and four more:

| Column | What it says |
|---|---|
| `fit` | yes, no or unclear |
| `fit_quote` | The words on the website that prove it |
| `fit_reason` | One sentence on why |
| `fit_page` | The page the quote came from: `/` is the homepage, anything else is the extra page the second look read. Empty when there is no quote. A no can have a quote and an empty `fit_page` (the quote was not matched to a page) |

`out/<your file>_fit.csv` is the same thing with only the yes rows. That is your list.


## How fast it is, and what it costs

Our test file was the HVAC list for Houston that the lesson 4 folder builds: 2,570 companies, every one with a website
in the file (run on 4 December 2026). 2,455 of those rows had a website to read. The other 115 rows held a Facebook,
directory or page-builder address, which is not the company's own site.

| | |
|---|---|
| Read from our own computer, free | 1,442 pages (about 6 in 10) |
| Sent on to Parallel | 912 pages, $0.91. These are websites our computer could not read (they refuse a script, need a browser, or would not connect), and the second looks |
| OpenAI | about $2.27 |
| Time | 220 seconds (under four minutes) |
| Total | $3.18 |

- Parallel: $1 per 1,000 pages, and only for the ones your computer could not read.
- OpenAI: about a tenth of a cent per website.

Reading from your own computer is free and slower than Parallel. We did not time a 100,000-site run, so time yours on
a small file and scale up; it is an estimate, not a promise. If you would rather pay Parallel to read all of them, add
`--no-local`, at $1 per 1,000.

The script tries to judge 150 sites a second. Your OpenAI account may allow less: look up your limit (OpenAI
Settings, Organization, Limits) and pass it with `--openai-rps`. If a service says "slow down", the script slows
itself to match.

Everything it pays for is saved in `out/cache.sqlite`. Run the same command again and it costs nothing. If a run stops
halfway, run it again and it picks up where it left off. If a key is refused or an account runs out of credit, it
stops and tells you, and so does a model name that OpenAI does not accept. It never leaves a blank answer: a website it
could not check comes back "unclear". A page that Parallel returned with no text is saved as empty, so it is not
retried; delete `out/cache.sqlite` if you want every page tried again.

## What to expect

On the test file: 1,161 yes, 1,054 no, 355 unclear.

- **The category would have got it wrong both ways.** Take the four categories that say HVAC or air conditioning
  (HVAC contractor, Air conditioning contractor, Air conditioning repair service, Heating contractor): 1,209 rows.
  137 of them came back no: parts stores, car shops, websites that pass your call on to somebody else. And 255 of the
  rows under every other category came back yes: air duct cleaning services, plumbers, handymen, appliance repair
  companies whose website says they do heating or air.
- **Unclear is mostly "nothing to read".** Of the 355: 115 had no website of their own in the file, and 103 websites
  could not be read by anyone (the address is dead, or the page is empty).
- **No quote, no yes.** 67 more of the 355 are rows where the model said yes and the script did not accept it: the
  quote was too short to prove anything (53), or it was not on the page (14). Read those yourself.
- **The second look.** 29 rows got their answer from a second page, because the homepage did not say what the
  company does (25 yes, 4 no).
- **The counts move a little between runs.** A different mix of pages gets read each time, and the model is not
  perfectly consistent, so a second run from scratch can differ by a few rows.
- **The second look can still be wrong.** On our tests it sometimes said yes to a company that only cleans ducts or
  installs water softeners when it read a services page. Read the `fit_quote` of the rows it changed.
- **Not every fit can be proven.** A company can do what you want and not say it on its website. Those come back no or
  unclear. Read a sample of them before you throw them away.
- **A parked or placeholder page is always unclear**, never a no, because it says nothing about the company.
- **It is not perfect.** The quote check stops made-up answers, but the model can still say yes on a quote that is
  close and not quite it. Read some of the yes rows too, and tighten `fit.md` when you see a pattern.
- **Changing `fit.md`** means every website is judged again (the OpenAI part). The website reads stay saved.
- **Disk space.** Every page it reads is saved, so 100,000 websites leaves a cache of a gigabyte or two in `out/`.

At the end it also prints any website that five or more rows share. On the test file that was Home Depot (25 rows),
Servpro (13), Firestone Complete Auto Care (10) and a dozen more: chains, not the local companies you are after.

## The skills folder

A skill is a plain text file that tells Claude Code how to use one tool: the address to call, how much to send at once,
the price, what every error means, and what we learned the hard way. There are two here:

- `skills/parallel-api.md`: reading web pages through Parallel.
- `skills/openai-api.md`: asking an OpenAI model one question about a page, and making it prove the answer.

Open them. They are short, and they are the part of this folder worth copying into your own projects.

How Claude Code finds them: when you open this folder, Claude Code reads `CLAUDE.md` first (it does that at the start
of every session). `CLAUDE.md` says where the two files are and when to read each one, so Claude Code opens the
Parallel one before anything that reads websites and the OpenAI one before anything that asks the model.

Claude Code can also find a skill by itself, in every project, when the file sits in its own skills folder
(`.claude/skills/<name>/SKILL.md` in a project, or `~/.claude/skills/<name>/SKILL.md` for all your projects). We kept
these two in a plain, visible folder instead, so you can read them. Both files already start with the `name` and
`description` lines Claude Code looks for, so you can copy one into your own skills folder as it is. Claude Code's own
page on skills: https://code.claude.com/docs/en/skills

When you find a better tool (a cheaper page reader, a different model), write a skill for it in the same shape and
tell Claude Code to use it. That is the whole trick.

## Files

```
qualify.py          the whole thing
fit.md              what a good fit is (you write this, or Claude Code writes it with you)
not_own_site.txt    domains that are not a business's own website (Facebook, Wix, Yelp and so on); add your own
examples/           a sample scrape (40 real Houston listings from a Google Maps scrape we ran; see Data below), and
                    example fit files for HVAC and for plumbing
skills/             what Claude Code reads about Parallel and OpenAI: endpoints, costs, rules we learned (see The
                    skills folder above)
CLAUDE.md           the instructions Claude Code follows in this folder
out/                results and the cache (made when you run it)
```

## Data

`not_own_site.txt` is a list of domains put together by us from our own scrapes. `examples/sample_scrape.csv` is a
small sample of public business listings (names, addresses, phone numbers) from a Google Maps scrape we ran, only
there so you can try the tool. Make your own list with the lesson 04 repo, and do not republish other people's
listings. `.gitignore` keeps your own CSV files, `.env` and `out/` out of git.

## Make it better

This is a starting point. Change one thing at a time, run it on the same 25 rows, and compare. Tell the community what
you changed and what it did.

- **The model.** `--model gpt-5-nano` is cheaper and `gpt-5` is slower and stronger. Run the same 200 rows through two
  models and read where they disagree.
- **The prompt.** `FIT_SYSTEM` in `qualify.py` is the instruction the model gets. Add a rule, rerun, and see if a wrong
  answer goes away without a new one showing up.
- **How many extra pages.** `MAX_EXTRA = 2` at the top of the fit section. Try 1 and try 3. How many more sites get an
  answer, and what does each extra page cost?
- **Which pages are off limits.** `SKIP_PAGE` lists the pages the script will never read. Add one, or remove one.
- **A different page reader.** `Pages.fetch` reads a page from your computer first and Parallel second. Swap Parallel
  for another service, or add a third step between the two. If you find a cheaper one, tell us.
- **A different question.** Change `fit.md` to ask for something else: do they have a booking page, do they say
  "emergency", do they work on commercial buildings?

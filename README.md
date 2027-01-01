# Qualify a Google Maps list

A Google Maps scrape gives you every company that showed up for your search. A lot of them are not the kind of company
you wanted. Search "ac repair" and you get heating and air companies, and you also get every car shop that fixes air
conditioning in cars.

This reads every company's website and marks each one a fit, or not, for what you sell. You open this folder in
Claude Code, tell it which file to check, and it does the rest.

## How it works

Every company goes through the same steps, in this order:

1. **Load the website.** Your own computer asks for the homepage and pulls the text and the links out. This is free.
   On our lists of local businesses it worked for 60 to 76 in 100 websites. The rest (sites that refuse a script, sites that
   need a real browser) go to [ListMiner](https://listminer.com), which is our own software. One credit reads 20 pages, a page
   that fails is free, and a new account comes with free credits. Only the home page is read first; the web address path in
   your file (`acme.com/houston`) is not used, so a company with many locations is judged from its main site.
2. **Ask the model about the homepage.** An AI model reads the text and the site's links and answers: yes, no or
   unclear. You write what a fit is, in plain words, in `fit.md`.
3. **A clear answer is final.** A yes needs a quote from the website, and the script checks that the quote is really
   on the page. No quote, no yes. A clear no stops here too.
4. **Unclear? Take a second look.** When the homepage does not say what the company does, the model also picks up to
   two more pages of the same site from the site's own links: services, what we do, about. It never picks contact,
   blog, privacy, careers or login pages.
5. **Read those pages** the same way: your computer first, ListMiner if that fails.
6. **Ask once more** with the homepage and the extra pages together. This answer is final. The quote can come from any
   page that was read, and the `fit_page` column says which one.

Only sites the homepage could not settle get a second look, and never more than two extra pages. The summary tells you
how many sites needed one and how many of those got an answer.

Your file needs a website for each company. A row with no website, or with only a Facebook or Yelp page, comes back
"unclear", because there is nothing to read. (Google Sites and netlify.app pages are read: small companies use them
as their real site.) Pages are checked for a valid certificate first; a site with a broken one is still read, because
many small sites have one, which is a trade-off you can change in `fetch_local_one`.

**Where your data goes.** The text of each website is sent to OpenAI, and the addresses of the sites your computer could not
read are sent to ListMiner, using your keys and your balance. You are responsible for following each website's rules and
Google's terms when you use a list like this.

## How to use it (with Claude Code)

1. Open this folder in Claude Code.
2. Put your scrape (a CSV) in the folder, or have its location ready.
3. Type something like:

   > Qualify my list. The file is hvac_houston.csv. I sell a call-answering service to heating and air conditioning companies.

Claude Code then walks you through it:

- **What a fit is.** If you already said it ("check if these are plumbing companies or offer plumbing services"),
  it writes that into `fit.md` in plain words and shows it to you. If not, it asks what you sell and who is a good
  fit. Read it and correct it. This file is the whole brain of the check.
- **Keys.** Before it spends anything, the first time, it asks for two keys and saves them for you: ListMiner
  (https://listminer.com/signup, then API Keys) and OpenAI (https://platform.openai.com).
- **Your own customers.** If you have customers already, it runs the check on their websites first. They buy from you, so
  they should come back as a yes. See "Test it on your own customers" below.
- **The cost.** It tells you how many websites there are and about what the run costs, before spending anything, and waits for your yes.
- **A 25-row try.** It checks 25 random rows and shows you some yes and no rows with their quotes and reasons. If the answers
  look wrong, tell it what is wrong and it fixes the rules.
- **The whole file.** Then it runs everything and tells you where your list is.

After that you can just talk to it: "why was this one a no?", "be stricter about plumbers", "only keep the ones with
more than ten reviews".

## Test it on your own customers

Put the websites of the companies that already buy from you in a small CSV and run your question on them first:

```bash
python3 qualify.py customers.csv
```

They already buy from you, so they should come back as a yes. Read the reason next to every one that does not, find the sentence in
`fit.md` that turned it away, change it, and run again. It costs about 10 cents for 250 companies.

The usual mistake is asking the website to prove too much. "Does the website prove that they make their own product in the US?"
throws out good companies that just don't say it. "Could this company buy from us?" keeps them. Stop when it is good, and don't
chase the last few: every change that wins one back can lose another.

## When a yes or no is not enough

"Is this an HVAC company" has a clear answer. "Could this company buy printed pouches from us" does not, so the yes pile stays big.
Then you check twice:

```bash
python3 second_check.py out/my_scrape_qualified.csv --estimate    # what it costs, spends nothing
python3 second_check.py out/my_scrape_qualified.csv               # strict check of every row that is not a no
python3 grade.py out/my_scrape_checked.csv --make 100             # 100 websites for you to read
python3 grade.py out/my_scrape_checked.csv --score                # how often is it right, and what does it miss?
```

You write the strict rules in `strict.md` (`examples/strict_pouches.md` is a finished one). The script reads the saved homepage
again, plus up to two more pages (products, shop, about), and gives every company four new columns:

| Column | What it says |
|---|---|
| `verdict` | clear, probable, not sure or no |
| `need` | how badly they need what you sell: strong, medium, weak or none |
| `proof` | the words on their website that show it |
| `why` | one sentence |

We tried both checks on 1,661 websites for CarePac, who print custom pouches and bags (31 December 2026), and had Claude read 154 of
them, without seeing the check's answers, to see how good they are:

| | Companies it keeps | Of 100 it keeps, right | Of 100 good companies, found |
|---|---|---|---|
| First check, the yes rows | 1,206 | 57 | 98 |
| Strict check, clear and probable | 732 | 85 | 88 |

So the first one loses almost nobody and lets a lot of wrong ones in. Most of the candle makers got through, for example: "sells
its own branded candles, which could be packaged in bags or pouches". The strict one is right far more often and loses one in
eight. That is why you use both: the wide check decides who stays on the list, and the strict one decides who you spend money on
first. Don't delete the rest. Come back to them.

The strict check cost $1.50 for 1,289 companies: 71 cents for OpenAI and 79 ListMiner credits for the extra pages. Those were
nearly all online shops, and most of them refuse to answer your own computer. On a list of local businesses the second part is
much smaller. `grade.py` is free.

## Or run it yourself

You need Python 3.9 or newer (we tested on 3.9, 3.13 and 3.15). Nothing to install. Copy `.env.example` to `.env`, paste the two keys in, edit `fit.md`, then:

```bash
python3 qualify.py my_scrape.csv --sample 25       # try 25 rows picked at random first
python3 qualify.py my_scrape.csv                   # the whole file
```

It shows about what the run will cost and asks before it spends anything. There is a sample to try it on:
`examples/sample_scrape.csv`, 40 paving, concrete and landscaping companies in Houston. (With the HVAC rules every one of them is a
no. Write in `fit.md` that you sell to paving companies.)

Options:

```
--sample 25                     25 rows picked at random (the same 25 every time)
--limit 25                      only the first 25 rows
--estimate                      show the website count and about what it costs, then stop
--fit examples/fit_hvac.md      use a different rules file (there is an HVAC example and a plumbing example)
--no-second-look                judge the homepage only, never read a second page (to see what the second look adds)
--col website="Company URL"     tell it the website column by hand, if it cannot find it
--model gpt-6-luna              the OpenAI model that reads the websites
--no-local                      read every website with ListMiner, never from your own computer
--yes                           do not ask before spending
--listminer-rpm 580             ListMiner calls a minute (one page each)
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
in the file. 2,455 of those rows had a website to read. The other 115 rows held a Facebook, directory or page-builder address,
which is not the company's own site. This is our run of 31 December 2026:

| | |
|---|---|
| Read from our own computer, free | 1,742 pages |
| Read by ListMiner | 272 pages, 14 credits ($0.14). These are websites our computer could not read, and some of the second looks |
| OpenAI | about $0.50 |
| Time | seven and a half minutes, with two other runs going at the same time |
| Total | about $0.65 |

- ListMiner: 1 credit for 20 new pages ($0.50 per 1,000 pages), and only for the ones your computer could not read. A page that
  fails is free.
- OpenAI: about 25 cents per 1,000 websites.

Online shops are different. On our coffee list, thousands of shops run on the same shop system, and it stops answering a computer
that opens hundreds of them in a row. About half of those websites went through ListMiner. All 8,256 cost about $5.

We did not time a 100,000-site run, so time yours on a small file and scale up; it is an estimate, not a promise.

The script tries to judge 150 sites a second. Your OpenAI account may allow less: look up your limit (OpenAI
Settings, Organization, Limits) and pass it with `--openai-rps`. If a service says "slow down", the script slows
itself to match.

Everything it pays for is saved in `out/cache.sqlite`. Run the same command again and it costs nothing. If a run stops
halfway, run it again and it picks up where it left off. If a key is refused or an account runs out of credit, it
stops and tells you, and so does a model name that OpenAI does not accept. It never leaves a blank answer: a website it
could not check comes back "unclear". A page that came back with no text is saved as empty, so it is not
retried; delete `out/cache.sqlite` if you want every page tried again.

## What to expect

On the test file, on 31 December 2026: 1,035 yes, 1,065 no, 470 unclear. (In the lesson you see our run of 4 December, with an
older model and another page reader: 1,161, 1,054 and 355. Most of the difference is companies that only clean air ducts, which the
old model let through, and websites that no longer open.)

- **The category would have got it wrong both ways.** Take the four categories that say HVAC or air conditioning
  (HVAC contractor, Air conditioning contractor, Air conditioning repair service, Heating contractor): 1,209 rows.
  131 of them came back no: parts stores, water heater plumbers, websites that pass your call on to somebody else. And
  172 of the rows under every other category came back yes: air duct cleaning services, plumbers, handymen, appliance
  repair companies whose website says they do heating or air.
- **Unclear is mostly "nothing to read".** Of the 470: 115 had no website of their own in the file, and 295 websites
  could not be read by anyone (the address is dead, the page is empty, or it only shows a bot check).
- **A no can mean that somebody else has the address now.** Five HVAC companies came back no because their website is about
  sports betting, insurance or web games. The company is still on Google Maps, with a phone number.
- **No quote, no yes.** When the model says yes and its quote is too short, or is not on the page, the script asks it
  once more and tells it what was wrong. If there is still no good quote, the row is unclear. Read those yourself.
- **The second look.** 30 websites needed one, because the homepage did not say what the company does. 10 became a yes, 13 a no.
- **The counts move a little between runs.** A different mix of pages gets read each time, and the model is not
  perfectly consistent, so a second run from scratch can differ by a few rows.
- **The second look can still be wrong.** On our tests it sometimes said yes to a company that only cleans ducts or
  installs water softeners when it read a services page. Read the `fit_quote` of the rows it changed.
- **Not every fit can be proven.** A company can do what you want and not say it on its website. Those come back no or
  unclear. Read a sample of them before you throw them away.
- **A parked or placeholder page is always unclear**, never a no, because it says nothing about the company.
- **Outside the United States?** Some big companies show your computer the version of their website for your country, and the
  check can call an American company "abroad". Read those rows before you delete them. Reading them with `--no-local` fixes some,
  not all.
- **It is not perfect.** The quote check stops made-up answers, but the model can still say yes on a quote that is
  close and not quite it. Read some of the yes rows too, and tighten `fit.md` when you see a pattern.
- **Changing `fit.md`** means every website is judged again (the OpenAI part). The website reads stay saved.
- **Disk space.** Every page it reads is saved, so 100,000 websites leaves a cache of a gigabyte or two in `out/`.

At the end it also prints any website that five or more rows share. On the test file that was Home Depot (25 rows),
Servpro (13), Firestone Complete Auto Care (10) and a dozen more: chains, not the local companies you are after.

## The skills folder

A skill is a plain text file that tells Claude Code how to use one tool: the address to call, how much to send at once,
the price, what every error means, and what we learned the hard way. There are three here:

- `skills/listminer-api.md`: reading web pages through ListMiner.
- `skills/openai-api.md`: asking an OpenAI model one question about a page, and making it prove the answer.
- `skills/parallel-api.md`: an optional second page reader. You do not need it.

Open them. They are short, and they are the part of this folder worth copying into your own projects.

How Claude Code finds them: when you open this folder, Claude Code reads `CLAUDE.md` first (it does that at the start
of every session). `CLAUDE.md` says where the two files are and when to read each one, so Claude Code opens the
ListMiner one before anything that reads websites and the OpenAI one before anything that asks the model.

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
second_check.py     the strict second check, for lists where a yes or no keeps too many
strict.md           the rules for it (you write this too)
grade.py            you read 100 websites, it tells you how often the check is right
not_own_site.txt    domains that are not a business's own website (Facebook, Wix, Yelp and so on); add your own
examples/           a sample scrape (40 real Houston listings from a Google Maps scrape we ran; see Data below), and
                    example fit files for HVAC, for plumbing and for a company that prints pouches and bags, with the
                    strict rules for the last one
skills/             what Claude Code reads about ListMiner and OpenAI: endpoints, costs, rules we learned (see The
                    skills folder above). parallel-api.md is a second page reader you don't need (see Make it better)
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

- **The model.** `--model gpt-6.1-terra` is stronger and costs ten times as much. Run the same 200 rows through two models
  and read where they disagree.
- **The prompt.** `FIT_SYSTEM` in `qualify.py` is the instruction the model gets. Add a rule, rerun, and see if a wrong
  answer goes away without a new one showing up.
- **How many extra pages.** `MAX_EXTRA = 2` at the top of the fit section. Try 1 and try 3. How many more sites get an
  answer, and what does each extra page cost?
- **Which pages are off limits.** `SKIP_PAGE` lists the pages the script will never read. Add one, or remove one.
- **A different page reader.** `Pages.fetch` reads a page from your computer first and ListMiner second. If you also have a key
  for [Parallel](https://parallel.ai) (add a line `PARALLEL_API_KEY=` with your key to `.env`), the pages ListMiner could not read
  are tried there as well, at $1 per 1,000. Swap in any other service the same way. If you find a cheaper one, tell us.
- **A different question.** Change `fit.md` to ask for something else: do they have a booking page, do they say
  "emergency", do they work on commercial buildings?

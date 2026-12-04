# Qualify a Google Maps list

This folder checks a Google Maps scrape against what the person sells. The person you are working with is probably not
a programmer and will not use a terminal. You run everything for them and explain what happened in plain words.

`qualify.py` does the work: it reads every company's website (from this computer first, which is free and works for
60 to 76 in 100 sites, and through Parallel only for the ones that fail), and an OpenAI model marks each company
yes, no or unclear using the rules in `fit.md`. Every yes needs a quote from the website, and the script checks the
quote is really on the page. When the homepage does not settle it, the model picks up to two more pages of the same
site (services, about), the script reads them, and the model answers once more; that answer is final. The `fit_page`
column says which page the quote came from. A clear yes or no on the homepage never gets a second look.
`README.md` explains the steps and the output columns.

It does not find missing websites, review counts or addresses. The scrape is expected to have a website for each
company already. Rows without one come back "unclear".

## Skills: read them before you use a service

You do not know Parallel or OpenAI's API by heart, and a guess costs the person money. Two plain text files in
`skills/` hold what we know about each service: the address to call, how much to send at once, the price, what every
error means, and what we learned the hard way.

- `skills/parallel-api.md`: read it before anything that reads websites.
- `skills/openai-api.md`: read it before anything that asks the model.

In a normal job that means: open both right before step 4 (the cost), because that is the first step that touches
either service. Open each one with your Read tool, one file per call, and never with `cat` or another shell command:
the person is watching the panel, and a line that says "Read parallel-api.md" shows them which file you opened. Once
per session is enough. Say in one line what each file is and what you took from
it ("I read the Parallel skill: my notes on reading websites through Parallel, $1 per 1,000 pages, 20 websites a call").
Read the one you need again before you change how `qualify.py` calls a service, or before you write any new code that
calls it. If the person wants a different tool (another page reader, another model), write a new skill file for it in
the same shape before you use it, and tell them where it is.

## When someone asks you to qualify or clean a list

Do these in order. Ask only the questions whose answers you do not already have. Explain as you go: say what each
thing is and why it matters, in plain words. The point is that they understand the method, not just press a button.

1. **Find their file.** If they did not say which file, ask. Any CSV with a header row and a website column works.

2. **Keys.** (Do step 3 and step 4 first if they have no keys yet: the estimate needs none.) The script needs `PARALLEL_API_KEY` and `OPENAI_API_KEY` in a file named `.env` in this folder. If `.env`
   is missing, copy `.env.example` to `.env`. If a key is empty, tell them which, where to get it (parallel.ai,
   platform.openai.com), and ask them to paste it. Parallel: make an account, create a key, add a few dollars. OpenAI: create a key under
   platform.openai.com, add a few dollars of credit, and set a monthly spending limit. Write it into `.env`. Never print a key back, never put one in any
   other file, and never show the contents of `.env`.

3. **What is a fit.** Often the person has already said it: "check if these companies are actually plumbing companies
   or offer plumbing services." That one sentence is enough. Write `fit.md` from it in plain words, with an "A fit"
   list and a "Not a fit" list, show it, and go on without a second round of questions. Only ask (what do you sell,
   and what kind of company is a good fit?) when they did not say. `examples/fit_plumbing.md` and
   `examples/fit_hvac.md` show the shape. Make "Not a fit" specific: the neighboring kinds of business that will be in
   the file but are not what they want. Looking at the category column of their file is a quick way to see which
   neighbors are in there. If `fit.md` already holds rules from an earlier job, replace them.

4. **Show the cost first.** Read the two skill files first (see Skills above). Then run `python3 qualify.py "<file>" --estimate`. Tell them both counts it prints: rows with no
   website in the file, and rows whose website is a Facebook, directory or page-builder address (not the company's
   own site, so nothing to read). Then give the estimated cost (an estimate, not a limit). If it cannot find the
   website column, read the header and pass `--col website="..."`. Wait for a yes to the cost before running anything.

5. **Try 25 rows.** Run `python3 qualify.py "<file>" --sample 25 --yes`. `--sample` picks rows at random, so the try
   includes the neighbors (suppliers, other trades) and not just the top of the file. Open
   `out/<file>_qualified.csv` and show them a small table: a few yes rows with their quotes, and several no and
   unclear rows with their reasons. Explain the trade-off: a wrong yes means an email to someone who is not a
   fit; a wrong no means a lost lead. Ask whether the answers look right. If not, fix `fit.md` and run the 25 again.

6. **Audit, then run the whole file.** Have them read the quote next to a few yes rows and the reason next to a few
   no rows, and check that the quote really proves the fit. When they say the sample looks right, repeat the cost
   from `--estimate` and wait for a yes, then run `python3 qualify.py "<file>" --yes`. A few thousand rows takes a few
   minutes. Reading from this computer is free and slower; `--no-local` pays Parallel to read every website
   ($1 per 1,000) and is faster. Time yourself on their file before promising a figure for a big one.

7. **Report.** How many websites were read for free and how many went to Parallel, how many needed a second look
   and how many of those got a yes or no, the yes / no / unclear counts, how many of the unclear ones had no website or would not load, what
   was spent, any website shared by five or more rows (a chain, a directory or a lead-generation site), and where the
   two files are: `out/<file>_qualified.csv` (everything) and `out/<file>_fit.csv` (only the yes rows, their list).

8. **One thing to change.** End by giving them one experiment, for example: tighten `fit.md` until one wrong yes goes
   away, or run `--no-second-look` and compare how many sites got an answer. They run it, compare, and post what
   they found in the community. Tools here are replaceable: if they find a cheaper reader or model, they should say so.

## Rules

- If the script stops with "STOPPED", a key was refused or an account is out of credit. Say which, and run the same
  command again once it is fixed. Nothing already paid for is lost.
- Everything paid for is saved in `out/cache.sqlite`. Never delete it without asking. Running again costs nothing.
- `--no-second-look` judges the homepage only. Because every answer is saved, run it after a normal run to see the
  answers before the second look, at no cost.
- Changing `fit.md` re-judges every website (a small OpenAI cost). The website reads stay saved.
- The skill files in `skills/` hold the endpoints, costs and the rules we learned for each service:
  `skills/parallel-api.md` and `skills/openai-api.md`. When to read them is in the Skills section above.
- Standard library only: do not add packages.

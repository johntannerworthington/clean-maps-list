# Qualify a Google Maps list

This folder checks a Google Maps scrape against what the person sells. The person you are working with is probably not
a programmer and will not use a terminal. You run everything for them and explain what happened in plain words.

`qualify.py` does the work: it reads every company's website (from this computer first, which is free and works for
60 to 76 in 100 sites, and through ListMiner only for the ones that fail), and an OpenAI model marks each company
yes, no or unclear using the rules in `fit.md`. Every yes needs a quote from the website, and the script checks the
quote is really on the page. When the homepage does not settle it, the model picks up to two more pages of the same
site (services, about), the script reads them, and the model answers once more; that answer is final. The `fit_page`
column says which page the quote came from. A clear yes or no on the homepage never gets a second look.
`README.md` explains the steps and the output columns.

Two more scripts are there for lists where a plain yes or no keeps too many companies: `second_check.py` reads the ones
that are left again, strictly, and `grade.py` tells the person how often the check is right. Step 8 says when.

It does not find missing websites, review counts or addresses. The scrape is expected to have a website for each
company already. Rows without one come back "unclear".

## Skills: read them before you use a service

You do not know ListMiner's or OpenAI's API by heart, and a guess costs the person money. Two plain text files in
`skills/` hold what we know about each service: the address to call, how much to send at once, the price, what every
error means, and what we learned the hard way.

- `skills/listminer-api.md`: read it before anything that reads websites.
- `skills/openai-api.md`: read it before anything that asks the model.

In a normal job that means: open both right before step 4 (the cost), because that is the first step that touches
either service. Open each one with your Read tool, one file per call, and never with `cat` or another shell command:
the person is watching the panel, and a line that says "Read listminer-api.md" shows them which file you opened. Once
per session is enough. Say in one line what each file is and what you took from
it ("I read the ListMiner skill: my notes on reading websites through ListMiner, 1 credit for 20 pages, failed pages are free").
Read the one you need again before you change how `qualify.py` calls a service, or before you write any new code that
calls it. If the person wants a different tool (another page reader, another model), write a new skill file for it in
the same shape before you use it, and tell them where it is.

## When someone asks you to qualify or clean a list

Do these in order. Ask only the questions whose answers you do not already have. Explain as you go: say what each
thing is and why it matters, in plain words. The point is that they understand the method, not just press a button.

1. **Find their file.** If they did not say which file, ask. Any CSV with a header row and a website column works.

2. **Keys.** (Do step 3 and step 4 first if they have no keys yet: the estimate needs none.) The script needs
   `LISTMINER_API_KEY` and `OPENAI_API_KEY` in a file named `.env` in this folder. If `.env`
   is missing, copy `.env.example` to `.env`. If a key is empty, tell them which, where to get it, and ask them to
   paste it. ListMiner: sign up at https://listminer.com/signup (a new account comes with free credits, no card), log in, open API
   Keys, click Create. OpenAI: create a key under platform.openai.com, add a few dollars of credit, and set a monthly spending
   limit. Write it into `.env`. Never print a key back, never put one in any
   other file, and never show the contents of `.env`.

3. **What is a fit.** Often the person has already said it: "check if these companies are actually plumbing companies
   or offer plumbing services." That one sentence is enough. Write `fit.md` from it in plain words, with an "A fit"
   list and a "Not a fit" list, show it, and go on without a second round of questions. Only ask (what do you sell,
   and what kind of company is a good fit?) when they did not say. `examples/fit_plumbing.md` and
   `examples/fit_hvac.md` show the shape. Make "Not a fit" specific: the neighboring kinds of business that will be in
   the file but are not what they want. Looking at the category column of their file is a quick way to see which
   neighbors are in there. If `fit.md` already holds rules from an earlier job, replace them.

   Then ask one thing: **do they already have customers?** If they do, that is the best test there is. Get the customers'
   websites into a small CSV (name, website) and run `python3 qualify.py customers.csv --yes` on it first. It costs about
   10 cents for 250 companies (tell them, and wait for the yes to the cost like in step 4). They already buy, so they should
   be a yes. Read every one that is not, find the sentence in `fit.md` that turned it away, change it, and run again. The
   usual mistake is asking the website to prove too much: "does the website prove that they make their own product in the US"
   throws out good companies that just don't say it, "could this company buy from me" keeps them. Do not chase the last few: every
   change that wins one back can lose another, so always run the whole customer file again and look at both.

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
   minutes. Reading from this computer is free; `--no-local` reads every website through ListMiner instead (1 credit for 20
   pages). Time yourself on their file before promising a figure for a big one.

7. **Report.** How many websites were read for free and how many went through ListMiner, how many needed a second look
   and how many of those got a yes or no, the yes / no / unclear counts, how many of the unclear ones had no website or would not load, what
   was spent, any website shared by five or more rows (a chain, a directory or a lead-generation site), and where the
   two files are: `out/<file>_qualified.csv` (everything) and `out/<file>_fit.csv` (only the yes rows, their list).

8. **When a yes or no is not enough.** Skip this for a plain list like "HVAC companies in Houston". Do it when the yes pile
   still holds many companies they would not call, or when they are about to pay for people and email addresses and the list
   is large. Explain it like this: the first check was wide on purpose, so it did not lose anybody. Now a strict one decides
   who comes first.
   1. Write `strict.md` with them: what they sell, what must be true, what is never a fit, and how strong the need is.
      `examples/strict_pouches.md` shows a finished one. Say for every kind of company in "Never" why it does not buy.
   2. `python3 second_check.py out/<file>_qualified.csv --estimate`, tell them the cost, wait for a yes. Then `--sample 25 --yes`,
      show them the rows with `verdict`, `need`, `proof` and `why`, fix `strict.md`, and only then the whole file with `--yes`.
   3. `python3 grade.py out/<file>_checked.csv --make 100` writes 100 websites in mixed order, some from every pile, without
      saying what the check thought. **The person reads them, not you**: they know who buys from them, and your answers would
      agree with the check for the wrong reasons. Then `--score`. Tell them the two numbers in plain words: how many of 100
      it kept they would email, and how many of 100 good companies it found. Then show them the reasons of the good ones it
      turned away. When several have the same reason, that is one sentence in the rules: change it, run everything again, and look
      at both sides (what came back, and what fell out).
   4. `out/<file>_clear_and_probable.csv` is who to find people for first. The rest of the yes pile is not garbage. In our own
      campaigns the companies a strict check had turned away said yes almost as often as the ones it kept. They come second.

9. **One thing to change.** End by giving them one experiment, for example: tighten `fit.md` until one wrong yes goes
   away, or run `--no-second-look` and compare how many sites got an answer. They run it, compare, and post what
   they found in the community. Tools here are replaceable: if they find a cheaper reader or model, they should say so.

## Rules

- If the script stops with "STOPPED", a key was refused or an account is out of credit. Say which, and run the same
  command again once it is fixed. Nothing already paid for is lost.
- Everything paid for is saved in `out/cache.sqlite`. Never delete it without asking. Running again costs nothing.
- `--no-second-look` judges the homepage only. Because every answer is saved, run it after a normal run to see the
  answers before the second look, at no cost.
- Changing `fit.md` re-judges every website (a small OpenAI cost). The website reads stay saved.
- Is the person outside the United States? Then some big companies show this computer the version of their website for that
  country, and the check can call an American company "abroad". Read the rows with that reason before anything is deleted.
  `--no-local` helps with some of them, not with all.
- Count before you say it is done: every row of their file must have an answer. A row the script could not check is "unclear"
  in the output, never missing.
- The skill files in `skills/` hold the endpoints, costs and the rules we learned for each service:
  `skills/listminer-api.md` and `skills/openai-api.md`. When to read them is in the Skills section above.
- `skills/parallel-api.md` is for a second page reader nobody needs. Only open it when the person has a Parallel key and wants to
  use it: with `PARALLEL_API_KEY` in `.env`, the pages ListMiner could not read are tried there too ($1 per 1,000).
- Standard library only: do not add packages.

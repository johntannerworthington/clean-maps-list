#!/usr/bin/env python3
"""
grade.py: how good is the check? You read some websites yourself, and this script compares your answers with the check's.

  python3 grade.py out/my_list_checked.csv --make 100     writes out/my_list_to_read.csv: 100 websites in mixed order
                                                          open each website, write yes or no in the column "you"
  python3 grade.py out/my_list_checked.csv --score        compares, and says what the check gets wrong

It takes the same number from every pile, also from the no pile, because that is where the missed companies are.
Works on the file second_check.py writes (column "verdict") and on the one qualify.py writes (column "fit").
Costs nothing. Standard library only.
"""
import argparse, collections, csv, pathlib, random, re, sys

from qualify import HERE, detect_columns, own_site

ORDER = ['clear', 'yes', 'probable', 'not sure', 'unclear', 'no']


def read(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('csv', help='a checked file: ..._checked.csv or ..._qualified.csv')
    ap.add_argument('--make', type=int, default=0, metavar='N', help='write N websites for you to read')
    ap.add_argument('--score', action='store_true', help='compare your answers with the check')
    a = ap.parse_args()
    src = pathlib.Path(a.csv)
    if not src.exists():
        sys.exit(f'{src} is not there.')
    header, rows = read(src)
    col = 'verdict' if 'verdict' in header else 'fit' if 'fit' in header else sys.exit('This file has no "verdict" or "fit" column.')
    cols = detect_columns(header, {})
    if 'website' not in cols:
        sys.exit(f'Could not tell which column holds the website. Columns: {header}')
    piles = collections.defaultdict(dict)                 # pile -> website -> name
    for r in rows:
        h = own_site(r[cols['website']])
        if h and (r[col] or '').strip():
            piles[r[col].strip().lower()].setdefault(h, r.get(cols.get('name', ''), ''))
    names = [p for p in ORDER if p in piles]
    paper = HERE / 'out' / (re.sub(r'_(checked|qualified)$', '', src.stem) + '_to_read.csv')

    if a.make:
        if paper.exists() and any((r.get('you') or '').strip() for r in read(paper)[1]):
            sys.exit(f'out/{paper.name} already holds answers of yours. Rename it first if you want a new set.')
        rnd, pick = random.Random(7), []
        each = max(1, a.make // max(1, len(names)))
        for p in names:
            pick += rnd.sample(sorted(piles[p].items()), min(each, len(piles[p])))
        rnd.shuffle(pick)
        paper.parent.mkdir(exist_ok=True)
        with open(paper, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['name', 'website', 'you', 'note'])
            w.writerows([n, 'https://' + h, '', ''] for h, n in pick)
        print(f'Wrote out/{paper.name}: {len(pick)} websites, {each} from each pile ({", ".join(names)}), in mixed order.')
        print('The answer of the check is not in the file on purpose. Open each website and write yes or no in the column "you".')
        print('Would you be happy to email them? Then it is a yes. If you cannot tell, leave it empty.')
        return
    if not a.score:
        sys.exit('Add --make 100 to get websites to read, or --score when you have filled in your answers.')
    if not paper.exists():
        sys.exit(f'out/{paper.name} is not there. Make it first with --make 100.')

    where = {h: p for p in names for h in piles[p]}
    seen, good, wrong = collections.Counter(), collections.Counter(), []
    for r in read(paper)[1]:
        you, h = (r.get('you') or '').strip().lower()[:1], own_site(r['website'])
        if you in ('y', 'n') and h in where:
            p = where[h]
            seen[p] += 1
            good[p] += you == 'y'
            if (you == 'y') != (p in ('clear', 'yes', 'probable')) and p not in ('not sure', 'unclear'):
                wrong.append((p, r['name'] or h, h, r.get('note', '')))
    if not seen:
        sys.exit(f'No answers yet in out/{paper.name}. Write yes or no in the column "you".')
    print(f'You read {sum(seen.values())} websites.\n')
    print(f'  {"pile":10} {"in the file":>12} {"you read":>9} {"you said yes":>13}   so in the whole file, about')
    about = {}
    for p in names:
        share = good[p] / seen[p] if seen[p] else 0
        about[p] = share * len(piles[p])
        print(f'  {p:10} {len(piles[p]):>12,} {seen[p]:>9} {good[p]:>13}   {about[p]:,.0f} good companies')
    kept = [p for p in names if p in ('clear', 'yes', 'probable')]
    in_kept, total = sum(len(piles[p]) for p in kept), sum(about.values())
    if in_kept and total:
        k = sum(about[p] for p in kept)
        print(f'\nOf every 100 companies you would email ({" and ".join(kept)}), about {100 * k / in_kept:.0f} are right.')
        print(f'Of every 100 good companies in the file, the check keeps about {100 * k / total:.0f}.')
        rest = max((p for p in names if p not in kept), key=lambda p: about[p], default='')
        if rest and about[rest] > 0:
            print(f'Most of the good ones it does not keep are in "{rest}".')
    print('With 25 websites from a pile these are rough numbers. They tell you where to look, not the third digit.')
    if wrong:
        print('\nRead these again. If you are right, change the question so it would get them right, and run the check again:')
        for p, name, h, note in wrong[:15]:
            print(f'  the check said {p:8} · {name} ({h})' + (f' · {note}' if note else ''))


if __name__ == '__main__':
    main()

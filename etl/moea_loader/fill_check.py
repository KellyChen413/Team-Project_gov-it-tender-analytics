import csv
import collections

rows = list(csv.DictReader(open("pcc_winner_A291.csv", encoding="utf-8-sig")))

name_ubn = collections.defaultdict(set)
for r in rows:
    if r["ubn"]:
        name_ubn[r["winner_name_raw"]].add(r["ubn"])

for name, ids in sorted(name_ubn.items()):
    if len(ids) > 1:
        print("衝突（同名不同統編）:", name, ids)

blank = sorted({r["winner_name_raw"] for r in rows if not r["ubn"]})
for name in blank:
    print(name, "→", name_ubn.get(name, "查無統編，需人工核對"))
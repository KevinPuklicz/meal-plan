"""Variety rules for the weekly plan.

    python3 tools/history.py show [--weeks 6]        # recent dinners, dish keys, blocked list
    python3 tools/history.py check tools/plan_<week>.json   # validate a new plan; exit 1 on problems

Every dinner in a plan carries three tags:
  dish     short normalized dish type, e.g. "chicken fajitas", "korean beef bowl",
           "baked cod", "shrimp stir-fry" — same dish from a different site = same key
  protein  one of: chicken, turkey, beef, salmon, white fish, shrimp, tofu, eggs, beans
  cuisine  e.g. mexican, korean, thai, indian, mediterranean, italian, american, chinese, cuban

Rules checked by `check` (the plan being checked is excluded from history):
  1. No dish key from the previous 6 weeks, unless it is a favorite (rule 6).
  2. No dinner on the "Not again" list (tools/blocked.json), by URL or dish key.
  3. At most 1 dinner per protein per week; chicken may have 2.
  4. At most 1 dinner using sweet potato per week.
  5. No cuisine twice in the same week.
  6. A favorite may not appear in any of the previous 3 weeks (so ≥4 weeks apart).
  7. Rotation: a protein used in last week's plan should appear at most once this week,
     and salmon/white fish not two weeks in a row → reported as warnings.
"""
import glob
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
LOOKBACK_DISH = 6
LOOKBACK_FAV = 3


def norm_url(u):
    return u.strip().rstrip("/").replace("http://", "https://").replace("://www.", "://")


def norm_key(s):
    return re.sub(r"\s+", " ", (s or "").lower().strip())


def load(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default


def plans():
    out = []
    for p in sorted(glob.glob(os.path.join(TOOLS, "plan_*.json"))):
        out.append(load(p, {}))
    return [p for p in out if p.get("week_of")]


def has_sweet_potato(d):
    return "sweet potato" in (d.get("name", "") + " " + d.get("note", "")).lower() or d.get("sweet_potato") is True


def show(weeks):
    ps = plans()[-weeks:]
    for p in ps:
        print(f"== {p['week_of']}")
        for d in p["dinners"]:
            print(f"   {d.get('dish','?'):28} {d.get('protein','?'):11} {d.get('cuisine','?'):14} {d['name']}")
    prot = Counter(d.get("protein") for p in ps for d in p["dinners"])
    print("\nProtein counts (last %d weeks): %s" % (len(ps), dict(prot.most_common())))
    sp = sum(has_sweet_potato(d) for p in ps for d in p["dinners"])
    print(f"Sweet potato dinners: {sp}")
    favs = load(os.path.join(TOOLS, "favorites.json"), [])
    recent_fav = {norm_url(d["url"]) for p in ps[-LOOKBACK_FAV:] for d in p["dinners"]}
    print("\nFavorites eligible this week (not in last %d weeks):" % LOOKBACK_FAV)
    for f in favs:
        if norm_url(f["url"]) not in recent_fav:
            print("   ", f["name"], f["url"])
    blocked = load(os.path.join(TOOLS, "blocked.json"), [])
    print("\nNot again (never use):")
    for b in blocked:
        print("   ", b.get("dish") or "-", "|", b["name"], b["url"])


def check(plan_path):
    plan = load(plan_path, None)
    if not plan:
        raise SystemExit(f"can't read {plan_path}")
    week = plan["week_of"]
    history = [p for p in plans() if p["week_of"] < week]
    favs = {norm_url(f["url"]) for f in load(os.path.join(TOOLS, "favorites.json"), [])}
    blocked = load(os.path.join(TOOLS, "blocked.json"), [])
    b_urls = {norm_url(b["url"]) for b in blocked}
    b_dish = {norm_key(b.get("dish")) for b in blocked if b.get("dish")}

    errors, warns = [], []
    dinners = plan["dinners"]
    for d in dinners:
        for k in ("dish", "protein", "cuisine"):
            if not d.get(k):
                errors.append(f"{d['name']}: missing '{k}' tag")

    recent_dish = {}
    for p in history[-LOOKBACK_DISH:]:
        for d in p["dinners"]:
            recent_dish.setdefault(norm_key(d.get("dish")), p["week_of"])
            recent_dish.setdefault(norm_url(d["url"]), p["week_of"])
    recent_fav = {norm_url(d["url"]): p["week_of"] for p in history[-LOOKBACK_FAV:] for d in p["dinners"]}

    for d in dinners:
        u, k = norm_url(d["url"]), norm_key(d.get("dish"))
        if u in b_urls or k in b_dish:
            errors.append(f"{d['name']}: on the Not again list")
        if u in favs:
            if u in recent_fav:
                errors.append(f"{d['name']}: favorite already used week of {recent_fav[u]} (favorites must skip {LOOKBACK_FAV} weeks)")
        else:
            hit = recent_dish.get(u) or recent_dish.get(k)
            if hit:
                errors.append(f"{d['name']}: dish '{d.get('dish')}' already made week of {hit}")

    prot = Counter(d.get("protein") for d in dinners)
    for pr, n in prot.items():
        if n > (2 if pr == "chicken" else 1):
            errors.append(f"protein '{pr}' used {n} times this week")
    sp = [d["name"] for d in dinners if has_sweet_potato(d)]
    if len(sp) > 1:
        errors.append(f"sweet potato in {len(sp)} dinners: {', '.join(sp)}")
    cu = Counter(d.get("cuisine") for d in dinners)
    for c, n in cu.items():
        if n > 1:
            errors.append(f"cuisine '{c}' used {n} times this week")
    keys = Counter(norm_key(d.get("dish")) for d in dinners)
    for k, n in keys.items():
        if n > 1:
            errors.append(f"dish '{k}' appears {n} times this week")

    if history:
        last = Counter(d.get("protein") for d in history[-1]["dinners"])
        for pr in ("salmon", "white fish"):
            if prot.get(pr) and last.get(pr):
                warns.append(f"{pr} was also in last week's plan — rotate if you can")

    for w in warns:
        print("WARN ", w)
    for x in errors:
        print("FAIL ", x)
    if errors:
        sys.exit(1)
    print(f"OK: {len(dinners)} dinners pass the variety rules")


if __name__ == "__main__":
    a = sys.argv
    if len(a) > 1 and a[1] == "check":
        check(a[2])
    else:
        show(int(a[a.index("--weeks") + 1]) if "--weeks" in a else LOOKBACK_DISH)

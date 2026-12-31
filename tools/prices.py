"""Price tools for the weekly plan.

    python3 tools/prices.py deals <week_of>             # every dinner/staple category, all stores, by unit price
    python3 tools/prices.py search <week_of> "<regex>"  # any other item
    python3 tools/prices.py pantry <week_of>            # shelf items bought in the last 6 weeks
    python3 tools/prices.py check tools/plan_<week>.json  # exit 1 on problems

week_of is the plan's Sunday. Only ads good for the whole shopping window, Friday
night to that Sunday, are shown, so an expiring flyer can't slip into the plan.

Unit prices are worked out only when the ad gives one clear size. "?" means the ad
covers several products or sizes, or gives none: read the text and compare by hand.

Every matched grocery line needs:
  nf_est    what the same quantity costs at No Frills without the match
  nf_basis  "flyer" (No Frills advertises it this week) or "estimate"
Savings shown in the email and on the page = nf_est - est.
"""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flyerkit as fk  # noqa: E402
import history  # noqa: E402

POSTAL = "N2L3G1"
MIN_SAVE = 0.25
LB = 453.592

# category: (include, exclude)
PREP = (r"breaded|batter|nugget|strips|popcorn|burger|patties|kabob|skewer|appetizer|\bring\b|cocktail|"
        r"smoked|marinated|stuffed|cooked|sausage|kolbassa|bacon|deli|soup|broth|bouillon|dog food|gift|"
        r"plant.based|(chicken|beef).?less\b|wiener|hot dog|(beef|veal) (&|and) pork|snack|chips|dumpling|roll|pot pie|noodle|meatball|entr[eé]e|wing|salami|pizza|"
        r"halal chicken nugget|treat|meals|sauce|pepperoni|flakes")
CATS = {
    "chicken": (r"chicken", PREP + r"|broth"),
    "ground poultry": (r"(ground|minced).*(turkey|chicken)", r"smoked|sausage"),
    "turkey": (r"turkey", PREP),
    "beef": (r"\bbeef\b|sirloin|\bsteak|stewing", PREP + r"|jerky|tuna|corned"),
    "salmon": (r"salmon|trout|char\b", PREP + r"|sushi|lox|gravlax"),
    "white fish": (r"\bcod\b|tilapia|haddock|\bsole\b|basa|pollock|polluck|halibut", PREP),
    "shrimp": (r"shrimp", PREP + r"|surimi"),
    "tofu": (r"tofu", r"dessert"),
    "eggs": (r"\beggs?\b", r"egg ?roll|eggo|nog|noodle|plant|chocolate|mini eggs|bites|creations|boiled|deviled|"
                          r"sandwich|pastry|gift|cadbury|yolk"),
    "beans & lentils": (r"lentil|chick ?pea|black bean|kidney bean|\bbeans\b", r"coffee|jelly|green bean|sausage|chips"),
    "almond milk": (r"almond (milk|breeze|beverage)|silk|so nice|earth's own|almond.*(1\.89|946)", r"chocolate|cookie|yogurt|creamer"),
    "frozen potatoes": (r"hash ?brown|diced potato|mccain|cavendish", r"pizza|cake|dessert"),
    "onions": (r"\bonions?\b", r"ring|pickled|fried|pancake|soup|chips|dip"),
    "sweet peppers": (r"peppers?\b", r"peppermint|pepperoni|jalape|stuffed|sauce|peppercorn|black pepper|roasted|ground pepper|salt"),
    "potatoes": (r"potato", r"chip|sweet|hash|fries|frozen|salad|mccain|pringles|crisps|gnocchi|snack"),
    "sweet potatoes": (r"sweet potato", r"chip|fries"),
    "broccoli & cauliflower": (r"broccoli|cauliflower", r"soup|pizza"),
    "mushrooms": (r"mushroom", r"soup|gift|marinated|crostini|sauce|pizza"),
    "greens & cabbage": (r"spinach|kale|cabbage|bok choy|romaine|lettuce", r"dip|kit|sauer|pickled|juice"),
    "carrots & celery": (r"carrot|celery", r"cake|juice"),
    "tomatoes & cucumbers": (r"tomato|cucumber", r"soup|sauce|ketchup|juice"),
    "zucchini, eggplant, squash, green beans": (r"zucchini|eggplant|squash|green bean", r"dip|spread"),
    "avocados, lemons, limes": (r"avocado|lemon|\blimes?\b", r"oil|juice|tea|pie|cake|drink|dip|guac|soda|water"),
    "canned tomatoes & coconut milk": (r"(diced|crushed|canned|unico|aylmer).*tomato|tomatoes.*(796|398)|coconut milk", r"soup|ketchup"),
    "rice & corn tortillas": (r"\brice\b|corn tortilla", r"cake|crisp|cracker|vinegar|noodle|krispies|pudding|flour|sushi|paper|cooker"),
    "yogurt, feta, cheese": (r"greek yog|feta|mozzarella|cheddar|cheese (bars|shred)", r"stick|cracker|pizza|string|cake|popcorn"),
}
PORK = re.compile(r"\b(pork|bacon|ham|prosciutto|pancetta|chorizo|salami|pepperoni)\b", re.I)
PORK_OK = re.compile(r"\b(no|not|without|skip|omit|leave out|instead of|turkey|chicken|beef) (the )?(pork|bacon|ham|chorizo|sausage)", re.I)
STAPLES = {"eggs": r"\beggs?\b", "almond milk": r"almond", "frozen potatoes": r"hash ?brown|frozen.*potato",
           "onions": r"\bonions?\b", "sweet peppers": r"peppers?\b"}
# Used within the week they're bought: fridge/freezer staples, and single cans or cartons.
PERISHABLE_PANTRY = (r"almond (milk|breeze)|silk|hash ?brown|yogurt|sour cream|coconut milk|broth|"
                     r"(beans?|chickpeas?|tomatoes|chestnuts|chiles)\b.*\d ?ml")


def shop_days(week_of):
    sun = date.fromisoformat(week_of)
    return sun - timedelta(days=2), sun  # they shop Friday night, Saturday or Sunday


def usable(item, week_of):
    fri, sun = shop_days(week_of)
    a, b = item.get("valid_from") or "", item.get("valid_to") or ""
    return bool(a and b) and a[:10] <= fri.isoformat() and b[:10] >= sun.isoformat()


def load_items(week_of):
    out, used = [], []
    for f in fk.get_flyers(POSTAL):
        its = [i for i in fk.get_items(f["id"]) if usable(i, week_of)]
        if its:
            used.append((f["merchant"], f["valid_from"][:10], f["valid_to"][:10], f["id"], len(its)))
        for i in its:
            i["merchant"], i["flyer_id"] = f["merchant"], f["id"]
            out.append(i)
    return out, used


def add_detail(items):
    def one(i):
        try:
            d = fk.get_item_detail(i["id"])
        except Exception:
            d = {}
        i["desc"] = re.sub(r"\s+", " ", d.get("description") or "").strip()
        i["per"] = (d.get("price_text") or "").strip()
        i["pre"] = (d.get("pre_price_text") or "").strip()
        i["story"] = (d.get("sale_story") or "").strip()
        return i
    with ThreadPoolExecutor(6) as ex:
        return list(ex.map(one, items))


def unit_price(i, count_ok=False):
    """(value, 'per 100 g' | 'per 100 mL' | 'each') or None when the ad isn't clear."""
    try:
        price = float(i["price"])
    except (TypeError, ValueError):
        return None
    text = f"{i['name']} {i.get('desc', '')}".lower()
    per = i.get("per", "").lower()
    if re.fullmatch(r"(/|per )?lb\.?( ?\$?[\d.,]+ ?/ ?kg)?", per) and not re.search(r"\blb bag|\bor\b", i["name"].lower()):
        return price / LB * 100, "per 100 g"
    if per and ("lb" in per or "when you buy" in per or "/100" in per):
        return None
    # A "$/kg" figure beside a price with no unit means the price is per lb.
    m = re.search(r"([\d.]+) ?/ ?kg", text)
    if m and abs(float(m.group(1)) / 2.2046 - price) < 0.06:
        return price / LB * 100, "per 100 g"
    if re.search(r"\bor\b|\d ?[-–/] ?\d+ ?(g|kg|ml|l)\b|buy \d|up to", text + " " + i.get("story", "").lower()) \
            or re.search(r"\d ?/|\bfor\b", i.get("pre", "").lower()):
        return None
    if count_ok:
        m = re.search(r"\b(6|12|18|30)\b ?(?:'s|pk|pack|ct|eggs)|\b(dozen)\b", text)
        if m:
            return price / (12 if m.group(2) else int(m.group(1))), "each"
    text = re.sub(r"(\d+) ?x ?(\d+(?:\.\d+)?) ?(kg|g|ml|l)\b",
                  lambda m: f"{int(m.group(1)) * float(m.group(2)):g} {m.group(3)}", text)
    sizes = set()
    for n, u in re.findall(r"(\d+(?:\.\d+)?) ?(kg|g|lb|ml|l)\b(?! ?per)", re.sub(r"\d+[-–]\d+ (per|ct per) lb|per lb", "", text)):
        k, base = {"kg": (1000, "g"), "g": (1, "g"), "lb": (LB, "g"), "ml": (1, "mL"), "l": (1000, "mL")}[u]
        sizes.add((round(float(n) * k), base))
    if not sizes or len({b for _, b in sizes}) > 1:
        return None
    lo, hi = min(sizes)[0], max(sizes)[0]
    if lo < 20 or hi > lo * 1.05:  # 3 lb and 1.36 kg are the same size; anything further apart is ambiguous
        return None
    return price / hi * 100, "per 100 " + next(iter(sizes))[1]


def show_items(items, count_ok=False):
    items = add_detail(items)
    for i in items:
        i["unit"] = unit_price(i, count_ok)
    nf = [i for i in items if "no frills" in i["merchant"].lower() and i["unit"]]
    best_nf = {}
    for i in nf:
        v, u = i["unit"]
        best_nf[u] = min(v, best_nf.get(u, 9e9))
    items.sort(key=lambda i: (i["unit"] is None, i["unit"][0] if i["unit"] else 0, float(i.get("price") or 999)))
    seen = set()
    for i in items:
        key = (i["merchant"], i["name"].lower(), i["price"])
        if key in seen:
            continue
        seen.add(key)
        isnf = "no frills" in i["merchant"].lower()
        u = f"${i['unit'][0]:.2f} {i['unit'][1]}" if i["unit"] else "?"
        less = ""
        if not isnf and i["unit"] and i["unit"][1] in best_nf and i["unit"][0] < best_nf[i["unit"][1]]:
            less = "  << below the cheapest No Frills ad here"
        extra = " | ".join(x for x in (i["desc"][:90], i["story"][:50]) if x)
        print(f"  {u:18} {'[NF] ' if isnf else ''}{i['merchant']}: {i['name'][:110]} — {i['pre']} ${i['price']} {i['per']}"
              f"{' | ' + extra if extra else ''}  (flyer_id {i['flyer_id']}, item_id {i['id']}){less}")


def header(week_of, used):
    fri, sun = shop_days(week_of)
    print(f"Ads usable from {fri} to {sun}:")
    for m, a, b, fid, n in used:
        print(f"  {m}: {a} to {b} (flyer {fid}, {n} items)")
    have = " ".join(u[0].lower() for u in used)
    for m in fk.DEFAULT_MERCHANTS:
        if m.lower() not in have:
            print(f"  WARN no usable {m} flyer yet")


def deals(week_of):
    items, used = load_items(week_of)
    header(week_of, used)
    priced = [i for i in items if i.get("price") and i.get("name")]
    for cat, (inc, exc) in CATS.items():
        hit = [i for i in priced if re.search(inc, i["name"], re.I) and not re.search(exc, i["name"], re.I)]
        print(f"\n## {cat}")
        show_items(hit, cat == "eggs") if hit else print("  nothing advertised")


def search(week_of, rx):
    items, used = load_items(week_of)
    header(week_of, used)
    hit = [i for i in items if i.get("price") and re.search(rx, i.get("name") or "", re.I)]
    show_items(hit, True) if hit else print("  no match")


def shelf(week_of, weeks=6):
    """[(week, grocery line)] for longer-keeping items bought in the previous weeks."""
    ps = [p for p in history.plans() if p["week_of"] < week_of][-weeks:]
    return [(p["week_of"], g) for p in ps for g in p["groceries"]
            if g["section"] == "Pantry" and not re.search(PERISHABLE_PANTRY, g["name"], re.I)]


def words(s):
    stop = {"ml", "kg", "gf", "gluten", "free", "labelled", "can", "jar", "pack", "bag", "large", "small", "frozen",
            "unico", "rooster", "corn", "dried", "roasted", "unsalted", "the", "and", "or"}
    w = {x.rstrip("s") for x in re.findall(r"[a-z]{3,}", s.lower())} - stop
    return {x[:-1] if x.endswith("oe") else x for x in w}


def pantry(week_of):
    print("Shelf items bought in the last 6 weeks. Assume jars, dry goods and sealed packs are partly left:")
    for w, g in shelf(week_of):
        print(f"  {w}  {g['name']} — {g['qty']}, {g['price']}")


def money(s):
    m = re.search(r"\$ ?(\d+(?:\.\d+)?)", s or "")
    return float(m.group(1)) if m else None


def check(path):
    plan = json.load(open(path))
    week = plan["week_of"]
    fails, warns = [], []
    flyers = {f["id"]: f for f in fk.get_flyers(POSTAL)}
    cache = {}
    saved = 0.0
    for g in plan["groceries"]:
        n = g["name"]
        if g.get("section") not in ("Proteins", "Produce", "Pantry"):
            fails.append(f"{n}: section '{g.get('section')}' won't render")
        if not isinstance(g.get("est"), (int, float)) or g["est"] <= 0:
            fails.append(f"{n}: est must be a positive number")
            continue
        if PORK.search(PORK_OK.sub("", n)):
            fails.append(f"{n}: looks like pork")
        m = g.get("match")
        if not m:
            continue
        f = flyers.get(m["flyer_id"])
        if not f:
            fails.append(f"{n}: flyer {m['flyer_id']} isn't a current ad")
            continue
        if "no frills" in f["merchant"].lower():
            fails.append(f"{n}: that's No Frills' own ad, so it isn't a price match")
        if f["id"] not in cache:
            cache[f["id"]] = {i["id"]: i for i in fk.get_items(f["id"])}
        i = cache[f["id"]].get(m["item_id"])
        if not i:
            fails.append(f"{n}: item {m['item_id']} isn't in that flyer")
            continue
        if not usable(i, week):
            fails.append(f"{n}: {f['merchant']} ad runs {i['valid_from'][:10]} to {i['valid_to'][:10]}, not good for the whole Friday-Sunday shopping window")
        add_detail([i])
        cond = f"{i['pre']} {i['per']}"
        if re.search(r"\d ?/|when you buy|member", cond, re.I):
            fails.append(f"{n}: the ad price is a multi-buy or member price ('{cond.strip()}'), which No Frills may refuse — drop the match")
        if i.get("price") and money(g["price"]) != float(i["price"]):
            warns.append(f"{n}: list says {g['price']} but the ad says ${i['price']} — fix it, or explain in the note (e.g. multi-buy)")
        if not isinstance(g.get("nf_est"), (int, float)) or g.get("nf_basis") not in ("flyer", "estimate"):
            fails.append(f"{n}: a match needs nf_est (number) and nf_basis (flyer|estimate)")
            continue
        s = g["nf_est"] - g["est"]
        if s < MIN_SAVE:
            fails.append(f"{n}: saves only ${s:.2f} against No Frills — drop the match")
        else:
            saved += s

    names = " | ".join(g["name"] for g in plan["groceries"])
    for k, rx in STAPLES.items():
        if not re.search(rx, names, re.I):
            fails.append(f"weekly staple missing: {k}")
    for d in plan["dinners"]:
        if PORK.search(PORK_OK.sub("", d["name"])):
            fails.append(f"{d['name']}: looks like pork")
    old = [(w, g["name"], words(g["name"])) for w, g in shelf(week)]
    for g in plan["groceries"]:
        if g["section"] != "Pantry" or re.search(PERISHABLE_PANTRY, g["name"], re.I):
            continue
        mine = words(g["name"])
        hits = [(w, o) for w, o, ow in old if mine and ow and (mine <= ow or ow <= mine)]
        if hits:
            w, o = hits[-1]
            warns.append(f"{g['name']}: bought '{o}' the week of {w} — move it to have_already unless it would be used up")

    total = sum(g["est"] for g in plan["groceries"] if isinstance(g.get("est"), (int, float)))
    prev = [sum(g["est"] for g in p["groceries"]) for p in history.plans() if p["week_of"] < week][-6:]
    if prev and total > sum(prev) / len(prev) * 1.1:
        warns.append(f"total ${total:.2f} is over 10% above the recent average (${sum(prev) / len(prev):.2f}) — "
                     "look for a cheaper dinner or shared ingredients")
    guess = sum(1 for g in plan["groceries"] if str(g["price"]).startswith("~"))
    for x in warns:
        print("WARN ", x)
    for x in fails:
        print("FAIL ", x)
    print(f"{len(plan['groceries'])} lines, total ${total:.2f}, matches save ${saved:.2f}, {guess} prices are estimates")
    if fails:
        sys.exit(1)
    print("OK: prices pass")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 2 and a[0] in ("deals", "pantry", "check"):
        {"deals": deals, "pantry": pantry, "check": check}[a[0]](a[1])
    elif len(a) == 3 and a[0] == "search":
        search(a[1], a[2])
    else:
        raise SystemExit(__doc__)

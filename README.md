# meal-plan

Weekly gluten-free dinner plan for No Frills Waterloo, with price-match proofs.

- **Latest week:** https://kevinpuklicz.github.io/meal-plan/
- Past weeks live in `weeks/<week>/`.
- Built every Friday by a Claude scheduled task: `tools/flyerkit.py` pulls Flipp flyer data and renders a boxed crop of each price-matched item; `tools/build_site.py` turns `tools/plan_<week>.json` into the page.

## Variety rules

- Each dinner in a plan has `dish`, `protein` and `cuisine` tags. `python3 tools/history.py check tools/plan_<week>.json` must pass before publishing: no dish from the last 6 weeks (from any site), max 1 per protein (2 for chicken), max 1 sweet-potato dinner, no repeated cuisine, favorites at most once every 4 weeks, nothing on the Not again list.
- `python3 tools/history.py show` prints the last 6 weeks, protein counts, eligible favorites and the Not again list.
- The email's **✕ Not again** link sends a "Not again: <meal>" email; the weekly run adds it to `tools/blocked.json` via `favorites.py block`.

## Price rules

- `python3 tools/prices.py deals <week_of>` compares every dinner and staple category across all the flyers by unit price, using only ads that are valid from Friday to Sunday of the shopping weekend. `search` looks up anything else.
- `python3 tools/prices.py pantry <week_of>` lists shelf items bought in the last 6 weeks. Items that should be left over go in the plan's `have_already` list instead of the groceries.
- `python3 tools/prices.py check tools/plan_<week>.json` must pass before publishing: every match is in date and at least $0.25 cheaper than No Frills, all staples are listed, and there is no pork.
- Each matched grocery has `nf_est` (No Frills cost for the same quantity) and `nf_basis` (`flyer` or `estimate`), which the page and email use to show savings.

## Creativity rules

- `history.py show` prints the creative-dinner brief, and `history.py check` enforces it: each dinner has a `format` (max 2 of any one per week) and a short `hook` shown in the email, and each week includes at least one cuisine not used in the last 6 weeks. Edit `CREATIVE` in `tools/history.py` to tune it.

## Stores and swaps

- No Frills price-matches FreshCo, Real Canadian Superstore, Food Basics, Metro, Sobeys, Walmart and Giant Tiger. The list is `DEFAULT_MERCHANTS` in `tools/flyerkit.py`.
- The email's **⇄ Swap** link sends a "Swap: <meal>" email. A second scheduled task replaces that dinner, records it in `tools/swaps.json` (`tools/swaps.py`) and emails an updated plan.

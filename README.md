# meal-plan

Weekly gluten-free dinner plan for No Frills Waterloo, with price-match proofs.

- **Latest week:** https://kevinpuklicz.github.io/meal-plan/
- Past weeks live in `weeks/<week>/`.
- Built every Friday by a Claude scheduled task: `tools/flyerkit.py` pulls Flipp flyer data and renders a boxed crop of each price-matched item; `tools/build_site.py` turns `tools/plan_<week>.json` into the page.

## Variety rules

- Each dinner in a plan has `dish`, `protein` and `cuisine` tags. `python3 tools/history.py check tools/plan_<week>.json` must pass before publishing: no dish from the last 6 weeks (from any site), max 1 per protein (2 for chicken), max 1 sweet-potato dinner, no repeated cuisine, favorites at most once every 4 weeks, nothing on the Not again list.
- `python3 tools/history.py show` prints the last 6 weeks, protein counts, eligible favorites and the Not again list.
- The email's **✕ Not again** link sends a "Not again: <meal>" email; the weekly run adds it to `tools/blocked.json` via `favorites.py block`.

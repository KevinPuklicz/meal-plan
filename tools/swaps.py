"""Track dinner swaps asked for with the email's "⇄ Swap" link (tools/swaps.json).

    python3 tools/swaps.py list
    python3 tools/swaps.py seen <gmail_message_id>      # exit 0 if already handled, 1 if new
    python3 tools/swaps.py add <gmail_message_id> --week YYYY-MM-DD --old-url "<url>" --new "<new dinner name>"
    python3 tools/swaps.py add <gmail_message_id> --week YYYY-MM-DD --skipped "<reason>"

Run `add` while the old dinner is still in the plan file, so its name and dish are
recorded. history.py check then keeps that dish out for 6 weeks.
"""
import argparse
import json
import os

TOOLS = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(TOOLS, "swaps.json")


def load():
    try:
        return json.load(open(PATH))
    except FileNotFoundError:
        return []


def norm(u):
    return (u or "").strip().rstrip("/").replace("http://", "https://").replace("://www.", "://")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "seen", "add"])
    ap.add_argument("id", nargs="?")
    ap.add_argument("--week")
    ap.add_argument("--old-url", default="")
    ap.add_argument("--new", default="")
    ap.add_argument("--skipped", default="")
    a = ap.parse_args()
    rows = load()
    if a.cmd == "list":
        for r in rows:
            print(r)
        return
    if not a.id:
        ap.error("needs a message id")
    known = any(r["id"] == a.id for r in rows)
    if a.cmd == "seen":
        print("already handled" if known else "new")
        raise SystemExit(0 if known else 1)
    if known:
        print("already handled")
        return
    if not a.week or not (a.skipped or (a.old_url and a.new)):
        ap.error("add needs --week, and either --skipped or both --old-url and --new")
    row = {"id": a.id, "week": a.week}
    if a.skipped:
        row["skipped"] = a.skipped
    else:
        plan = json.load(open(os.path.join(TOOLS, f"plan_{a.week}.json")))
        old = next((d for d in plan["dinners"] if norm(d["url"]) == norm(a.old_url)), None)
        if not old:
            raise SystemExit(f"{a.old_url} isn't in the plan for {a.week}")
        row.update(old=old["name"], old_url=old["url"], old_dish=old.get("dish", ""), new=a.new)
    rows.append(row)
    json.dump(rows, open(PATH, "w"), indent=1, ensure_ascii=False)
    print("saved", row)


if __name__ == "__main__":
    main()

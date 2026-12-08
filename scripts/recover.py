"""Mark interrupted writes uncertain, offline only. Never replay an ERP write."""
import argparse
import json
import time

from app.store import Store


def recover(path):
    store = Store(path)
    count = 0
    with store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        for row in db.execute("SELECT id,payload FROM drafts").fetchall():
            draft = json.loads(row["payload"])
            if draft["status"] != "executing":
                continue
            draft.update(status="uncertain", error="Worker was interrupted. Reconcile with the ERP using this draft ID before resubmitting.", version=draft["version"] + 1)
            draft["trace"].append({"event": "recovery", "result": "uncertain", "at": time.time()})
            db.execute("UPDATE drafts SET payload=? WHERE id=?", (json.dumps(draft), row["id"]))
            count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--server-stopped", action="store_true", required=True, help="Confirm the application workers are stopped")
    args = parser.parse_args()
    print("Interrupted writes marked uncertain:", recover(args.database))

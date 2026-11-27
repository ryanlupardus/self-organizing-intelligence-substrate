"""Independent event reducer for the finite custody ledger."""

from collections import Counter


def audit_journal(events, catalog, allow_destroy=False):
    inventory = {}
    holders = {}
    packets, verified_data, receipts = {}, set(), set()
    staged, decisions = {}, {}
    generation = {}

    def fail(index, message):
        raise ValueError(f"Custody journal entry {index}: {message}")

    def transfer_key(tx):
        return (tx["source"], tx["destination"], tx["generation"], tx["serial"],
                tx["key"], tx["slot"], tx["artifact"])

    for index, event in enumerate(events):
        action = event["event"]
        if action == "initial":
            inventory = {name: set(keys) for name, keys in event["inventory"].items()}
            holders = {name: {tuple(item) for item in keys} for name, keys in event["slots"].items()}
            generation = dict.fromkeys(inventory, 0)
        elif action == "send":
            packets[event["id"]] = (event["kind"], event["subject"], event["payload"])
        elif action == "corrupt":
            kind, subject, _ = packets[event["id"]]
            packets[event["id"]] = (kind, subject, event["payload"])
        elif action == "deliver" and event["kind"] in ("data", "receipt"):
            kind, subject, payload = packets[event["id"]]
            tx = transfer_key(subject)
            source, dest, _, _, key, _, artifact = tx
            if kind == "data" and (event["sender"], event["receiver"]) == (source, dest):
                if payload["sha256"] == artifact == catalog.get(key):
                    verified_data.add((tx, generation[dest]))
            elif kind == "receipt" and (event["sender"], event["receiver"]) == (dest, source):
                receipts.add((tx, payload))
        elif action == "fault" and event["action"] == "destroy":
            if not allow_destroy:
                fail(index, "destruction outside the ordinary fault model")
            for name in event["nodes"]:
                inventory[name].clear()
                holders[name].clear()
                generation[name] += 1
                staged = {tx: row for tx, row in staged.items() if tx[1] != name}
        elif action == "installation":
            if event["artifact"] != catalog.get(event["key"]):
                fail(index, "installed artifact differs from admission index")
            inventory[event["node"]].add(event["key"])
        elif action == "eviction":
            name, key = event["node"], event["key"]
            if any(held == key for held, _ in holders[name]) or any(
                tx[1] == name and tx[4] == key and state == "prepared" for tx, (_, state) in staged.items()
            ):
                fail(index, "evicted a protected executable")
            inventory[name].remove(key)
        elif action in ("destination_prepared", "receipt_issued", "source_released_slot", "destination_committed",
                        "source_abort", "destination_abort"):
            tx = transfer_key(event["tx"])
            source, dest, _, _, key, slot, artifact = tx
            admission = event.get("admission")
            if catalog.get(key) != artifact:
                fail(index, "transfer bound to a different artifact")
            if action == "destination_prepared":
                if tx in staged or key not in inventory[dest] or (tx, generation[dest]) not in verified_data:
                    fail(index, "prepared without delivered exact bytes and local installation")
                staged[tx] = (admission, "prepared")
            elif action == "receipt_issued":
                if staged.get(tx) != (admission, "prepared") or key not in inventory[dest]:
                    fail(index, "receipt lacked a durable prepared copy")
            elif action == "source_released_slot":
                if (tx in decisions or (key, slot) not in holders[source] or key not in inventory[source]
                        or staged.get(tx) != (admission, "prepared") or (tx, admission) not in receipts):
                    fail(index, "retirement lacked matching durable admission and received receipt")
                holders[source].remove((key, slot))
                decisions[tx] = "commit"
            elif action == "destination_committed":
                if decisions.get(tx) != "commit" or staged.get(tx) != (admission, "prepared"):
                    fail(index, "destination promoted an uncommitted prepare")
                if (key, slot) in holders[dest]:
                    fail(index, "duplicate slot at destination")
                staged[tx] = (admission, "committed")
                holders[dest].add((key, slot))
            elif action == "source_abort":
                if tx in decisions or (key, slot) not in holders[source]:
                    fail(index, "source aborted without retaining an owned executable")
                decisions[tx] = "abort"
            elif decisions.get(tx) != "abort":
                fail(index, "destination discarded a prepare without source abort")
            else:
                staged[tx] = (None, "aborted")

    derived = Counter(slot for slots in holders.values() for slot in slots)
    derived.update((tx[4], tx[5]) for tx, (_, state) in staged.items()
                   if state == "prepared" and decisions.get(tx) == "commit")
    expected = Counter(tuple(slot) for slots in events[0]["slots"].values() for slot in slots)
    if not allow_destroy and derived != expected:
        fail(len(events), "final custody token inventory changed")
    return {"entries": len(events), "commits": sum(value == "commit" for value in decisions.values()),
            "aborts": sum(value == "abort" for value in decisions.values())}

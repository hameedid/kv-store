import json
import os
import sys
import time


def store_value(entries, key, value):
    for index, (stored_key, _) in enumerate(entries):
        if stored_key == key:
            entries[index] = (key, value)
            return
    entries.append((key, value))


def write_record(log, record):
    log.write(json.dumps(record) + "\n")
    log.flush()
    os.fsync(log.fileno())


def apply_record(entries, expirations, record):
    """Apply one append-only record to the in-memory index."""
    if not record:
        entries.clear()
        expirations.clear()
        return
    if record[0] is None:
        for operation in record[1]:
            apply_record(entries, expirations, operation)
        return
    if len(record) == 4 and record[0] == "UPDATE":
        _, key, value, deadline = record
        store_value(entries, key, value)
        if deadline is None:
            expirations[:] = [item for item in expirations if item[0] != key]
        else:
            store_value(expirations, key, deadline)
        return
    if len(record) == 3 and record[0] == "EXPIRE":
        _, key, deadline = record
        store_value(expirations, key, deadline)
        return

    pairs = record if isinstance(record[0], list) else [record]
    for key, value in pairs:
        expirations[:] = [item for item in expirations if item[0] != key]
        if value is None:
            entries[:] = [item for item in entries if item[0] != key]
        else:
            store_value(entries, key, value)


def main():
    entries = []
    expirations = []

    with open("data.db", "a+", encoding="utf-8") as log:
        log.seek(0)
        for record in log:
            apply_record(entries, expirations, json.loads(record))

        pending = None
        saved_entries = []
        saved_expirations = []

        def record_write(record):
            if pending is None:
                write_record(log, record)
            else:
                pending.append(record)
            apply_record(entries, expirations, record)

        def update_value(key, value):
            """Replace a value and preserve its active expiration."""
            deadline = next((end for name, end in expirations if name == key), None)
            record_write(["UPDATE", key, value, deadline])

        for line in sys.stdin:
            parts = line.strip().split(maxsplit=2)
            if not parts:
                continue

            now = time.time_ns()
            for key, deadline in expirations[:]:
                if deadline <= now:
                    apply_record(entries, expirations, [key, None])
            command = parts[0].upper()
            if command == "EXIT" and len(parts) == 1:
                break
            if command == "BEGIN" and len(parts) == 1:
                if pending is not None:
                    print("ERROR", flush=True)
                    continue
                pending = []
                saved_entries = entries.copy()
                saved_expirations = expirations.copy()
                print("OK", flush=True)
            elif command in ("COMMIT", "ABORT") and len(parts) == 1:
                if pending is None:
                    print("ERROR", flush=True)
                    continue
                if command == "ABORT":
                    entries[:] = saved_entries
                    expirations[:] = saved_expirations
                elif pending:
                    write_record(log, [None, pending])
                pending = None
                print("OK", flush=True)
            elif command == "SET" and len(parts) == 3:
                _, key, value = parts
                record_write([key, value])
                print("OK", flush=True)
            elif command == "GET" and len(parts) == 2:
                value = next(
                    (value for key, value in entries if key == parts[1]),
                    "",
                )
                print(value, flush=True)
            elif command == "EXPIRE" and len(parts) == 3:
                _, key, seconds_text = parts
                try:
                    seconds = int(seconds_text)
                except ValueError:
                    print("ERROR", flush=True)
                    continue
                found = any(stored_key == key for stored_key, _ in entries)
                if found:
                    record = [key, None]
                    if seconds > 0:
                        deadline = time.time_ns() + seconds * 1_000_000_000
                        record = ["EXPIRE", key, deadline]
                    record_write(record)
                print(int(found), flush=True)
            elif command == "TTL" and len(parts) == 2:
                key = parts[1]
                deadline = next((end for name, end in expirations if name == key), None)
                if deadline is not None:
                    print((deadline - now + 999_999_999) // 1_000_000_000, flush=True)
                else:
                    found = any(name == key for name, _ in entries)
                    print(-1 if found else -2, flush=True)
            elif command == "FLUSHDB" and len(parts) == 1:
                record_write([])
                print("OK", flush=True)
            elif command == "MSET":
                args = line.split()[1:]
                if not args or len(args) % 2:
                    print("ERROR", flush=True)
                    continue
                pairs = [[key, value] for key, value in zip(args[::2], args[1::2])]
                record_write(pairs)
                print("OK", flush=True)
            elif command == "MGET" and len(parts) >= 2:
                for requested_key in line.split()[1:]:
                    value = next(
                        (value for key, value in entries if key == requested_key),
                        "",
                    )
                    print(value, flush=True)
                print("END", flush=True)
            elif command == "RANGE" and len(line.split()) == 3:
                _, start, end = line.split()
                keys = (
                    key for key, _ in entries
                    if (start == '""' or start <= key)
                    and (end == '""' or key <= end)
                )
                for key in sorted(keys):
                    print(key, flush=True)
                print("END", flush=True)
            elif command in ("INCR", "DECR") and len(parts) == 2:
                key = parts[1]
                value = next((value for name, value in entries if name == key), "0")
                try:
                    number = int(value) + (1 if command == "INCR" else -1)
                except (TypeError, ValueError):
                    print("ERROR", flush=True)
                    continue
                update_value(key, str(number))
                print(number, flush=True)
            elif command in ("HSET", "HGET", "HGETALL"):
                args = line.strip().split(maxsplit=3)
                required = {"HSET": 4, "HGET": 3, "HGETALL": 2}
                if len(args) != required[command]:
                    print("ERROR", flush=True)
                    continue
                key = args[1]
                current = next((value for name, value in entries if name == key), None)
                if current is not None and (
                    not isinstance(current, list) or current[0] != "hash"
                ):
                    print("ERROR", flush=True)
                    continue
                fields = [] if current is None else current[1]
                if command == "HSET":
                    _, _, field, value = args
                    added = not any(name == field for name, _ in fields)
                    updated = fields.copy()
                    store_value(updated, field, value)
                    update_value(key, ["hash", updated])
                    print(int(added), flush=True)
                elif command == "HGET":
                    value = next((value for name, value in fields if name == args[2]), "")
                    print(value, flush=True)
                else:
                    lines = [item for pair in sorted(fields) for item in pair]
                    print("\n".join([*lines, "END"]), flush=True)
            elif command in ("LPUSH", "RPUSH", "LRANGE", "LPOP", "RPOP"):
                args = line.split() if command == "LRANGE" else parts
                if command == "LRANGE":
                    required = 4
                elif command in ("LPOP", "RPOP"):
                    required = 2
                else:
                    required = 3
                if len(args) != required:
                    print("ERROR", flush=True)
                    continue
                key = args[1]
                current = next((value for name, value in entries if name == key), None)
                if current is not None and (
                    not isinstance(current, list) or current[0] != "list"
                ):
                    print("ERROR", flush=True)
                    continue
                items = [] if current is None else current[1]
                if command in ("LPOP", "RPOP"):
                    if not items:
                        print("", flush=True)
                        continue
                    index = 0 if command == "LPOP" else -1
                    updated = items.copy()
                    value = updated.pop(index)
                    if updated:
                        update_value(key, ["list", updated])
                    else:
                        record_write([key, None])
                    print(value, flush=True)
                elif command == "LRANGE":
                    try:
                        start, stop = map(int, args[2:])
                    except ValueError:
                        print("ERROR", flush=True)
                        continue
                    if start < 0:
                        start = max(0, len(items) + start)
                    if stop < 0:
                        stop += len(items)
                    selected = items[start:stop + 1] if stop >= 0 else []
                    print("\n".join([*selected, "END"]), flush=True)
                else:
                    value = args[2]
                    updated = [value] + items if command == "LPUSH" else items + [value]
                    update_value(key, ["list", updated])
                    print(len(updated), flush=True)
            elif command in ("EXISTS", "DEL") and len(parts) == 2:
                key = parts[1]
                found = any(stored_key == key for stored_key, _ in entries)
                if command == "DEL" and found:
                    record_write([key, None])
                print(int(found), flush=True)
            else:
                print("ERROR", flush=True)


if __name__ == "__main__":
    main()

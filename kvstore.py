import json
import os
import sys


def store_value(entries, key, value):
    for index, (stored_key, _) in enumerate(entries):
        if stored_key == key:
            entries[index] = (key, value)
            return
    entries.append((key, value))


def append_record(log, key, value):
    write_record(log, [key, value])


def write_record(log, record):
    log.write(json.dumps(record) + "\n")
    log.flush()
    os.fsync(log.fileno())


def main():
    entries = []

    with open("data.db", "a+", encoding="utf-8") as log:
        log.seek(0)
        for record in log:
            data = json.loads(record)
            pairs = data if isinstance(data[0], list) else [data]
            for key, value in pairs:
                if value is None:
                    entries[:] = [entry for entry in entries if entry[0] != key]
                else:
                    store_value(entries, key, value)

        for line in sys.stdin:
            parts = line.strip().split(maxsplit=2)
            if not parts:
                continue

            command = parts[0].upper()
            if command == "EXIT" and len(parts) == 1:
                break
            if command == "SET" and len(parts) == 3:
                _, key, value = parts
                append_record(log, key, value)
                store_value(entries, key, value)
                print("OK", flush=True)
            elif command == "GET" and len(parts) == 2:
                value = next(
                    (value for key, value in entries if key == parts[1]),
                    "",
                )
                print(value, flush=True)
            elif command == "MSET":
                args = line.split()[1:]
                if not args or len(args) % 2:
                    print("ERROR", flush=True)
                    continue
                pairs = list(zip(args[::2], args[1::2]))
                write_record(log, pairs)
                for key, value in pairs:
                    store_value(entries, key, value)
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
                for key in sorted(key for key, _ in entries if start <= key <= end):
                    print(key, flush=True)
                print("END", flush=True)
            elif command in ("EXISTS", "DEL") and len(parts) == 2:
                key = parts[1]
                found = any(stored_key == key for stored_key, _ in entries)
                if command == "DEL" and found:
                    append_record(log, key, None)
                    entries[:] = [entry for entry in entries if entry[0] != key]
                print(int(found), flush=True)
            else:
                print("ERROR", flush=True)


if __name__ == "__main__":
    main()

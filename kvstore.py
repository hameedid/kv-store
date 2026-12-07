import json
import os
import sys


def store_value(entries, key, value):
    for index, (stored_key, _) in enumerate(entries):
        if stored_key == key:
            entries[index] = (key, value)
            return
    entries.append((key, value))


def main():
    entries = []

    with open("data.db", "a+", encoding="utf-8") as log:
        log.seek(0)
        for record in log:
            key, value = json.loads(record)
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
                log.write(json.dumps([key, value]) + "\n")
                log.flush()
                os.fsync(log.fileno())
                store_value(entries, key, value)
                print("OK", flush=True)
            elif command == "GET" and len(parts) == 2:
                value = next(
                    (value for key, value in entries if key == parts[1]),
                    "NOT FOUND",
                )
                print(value, flush=True)
            else:
                print("ERROR", flush=True)


if __name__ == "__main__":
    main()

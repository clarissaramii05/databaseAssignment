"""Simple key-value database."""

import copy
import json
import math
import os
import sys
import time
from pathlib import Path

MISSING = "(nil)"


class Database:
    # Each entry stores the key, data type, value and expiration time.

    def __init__(self, filename="data.db"):
        self.path = Path(filename)
        self.path.touch(exist_ok=True)
        self.entries = []
        self.pending = None
        self.backup = None
        # Load the saved changes when the program starts.
        with self.path.open("rb") as log:
            for line in log:
                if not line.endswith(b"\n"):
                    continue
                try:
                    changes = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                self.apply(changes)

    def find(self, key):
        # Search the list for the key.
        for index in range(len(self.entries)):
            if self.entries[index][0] == key:
                return index
        return -1

    def get_entry(self, key):
        index = self.find(key)
        if index == -1:
            return None
        entry = self.entries[index]
        if entry[3] is not None and entry[3] <= time.time():
            return None
        return entry

    def apply(self, changes):
        for change in changes:
            if change[0] == "clear":
                self.entries.clear()
            elif change[0] == "delete":
                index = self.find(change[1])
                if index != -1:
                    self.entries.pop(index)
            else:
                entry = copy.deepcopy(change[1:])
                index = self.find(entry[0])
                if index == -1:
                    self.entries.append(entry)
                else:
                    self.entries[index] = entry

    def append(self, changes):
        # Add new changes to the end of data.db.
        if not changes:
            return
        # Flush and fsync make sure the changes reach disk before returning OK.
        with self.path.open("a+b") as log:
            # Skip an unfinished record if the program crashed.
            if log.seek(0, os.SEEK_END):
                log.seek(-1, os.SEEK_END)
                if log.read(1) != b"\n":
                    log.write(b"!\n")
            log.write((json.dumps(changes) + "\n").encode("utf-8"))
            log.flush()
            os.fsync(log.fileno())

    def change(self, changes):
        # Only save to disk once a transaction is committed.
        if self.pending is None:
            self.append(changes)
        else:
            self.pending.extend(copy.deepcopy(changes))
        self.apply(changes)

    def put(self, key, kind, value, deadline=None):
        self.change([["put", key, kind, value, deadline]])

    def string(self, key):
        entry = self.get_entry(key)
        if entry is None:
            return MISSING
        if entry[1] != "string":
            return "ERR wrong type"
        return entry[2]

    def collection(self, key, kind):
        entry = self.get_entry(key)
        if entry is None:
            return [], None
        if entry[1] != kind:
            raise ValueError("wrong type")
        return copy.deepcopy(entry[2]), entry[3]

    def transaction(self, command):
        if command == "BEGIN":
            if self.pending is not None:
                raise ValueError("transaction already active")
            self.backup = copy.deepcopy(self.entries)
            self.pending = []
        else:
            if self.pending is None:
                raise ValueError("no active transaction")
            if command == "COMMIT":
                self.append(self.pending)
            else:
                self.entries = self.backup
            self.pending = None
            self.backup = None
        return "OK"

    def execute(self, line):
        # Split the input into the command and its arguments.
        parts = line.strip().split()
        if not parts:
            return None
        command = parts[0].upper()
        args = parts[1:]
        try:
            return self.dispatch(command, args)
        except (ValueError, IndexError) as error:
            return f"ERR {error}"

    def dispatch(self, command, args):
        if command in ("BEGIN", "COMMIT", "ABORT", "FLUSHDB"):
            require(args, 0)
            if command == "FLUSHDB":
                self.change([["clear"]])
                return "OK"
            return self.transaction(command)
        if command == "SET":
            if len(args) < 2:
                raise ValueError("SET needs a key and value")
            self.put(args[0], "string", " ".join(args[1:]))
            return "OK"
        if command == "MSET":
            if not args or len(args) % 2:
                raise ValueError("MSET needs key-value pairs")
            changes = []
            for i in range(0, len(args), 2):
                key = args[i]
                value = args[i + 1]
                changes.append(["put", key, "string", value, None])
            self.change(changes)
            return "OK"
        if command == "MGET":
            if not args:
                raise ValueError("MGET needs keys")
            values = []
            for key in args:
                values.append(self.string(key))
            return "\n".join(values)
        if command == "RANGE":
            require(args, 2)
            keys = []
            start, end = args
            if start == '""':
                start = ""
            if end == '""':
                end = ""
            for entry in self.entries:
                key = entry[0]
                in_range = (not start or start <= key) and (not end or key <= end)
                if in_range and self.get_entry(key) is not None:
                    keys.append(key)
            keys.sort()
            keys.append("END")
            return "\n".join(keys)
        if command in ("HSET", "HGET", "HGETALL"):
            return self.hash_command(command, args)
        if command in ("LPUSH", "RPUSH", "LRANGE", "LPOP"):
            return self.list_command(command, args)
        if command in ("GET", "DEL", "EXISTS", "EXPIRE", "TTL", "INCR", "DECR"):
            return self.key_command(command, args)
        return "ERR unknown command"

    def key_command(self, command, args):
        if command == "EXPIRE":
            require(args, 2)
        else:
            require(args, 1)
        key = args[0]
        entry = self.get_entry(key)
        if command == "GET":
            if entry is None:
                return ""
            return self.string(key)
        if command == "EXISTS":
            if entry is None:
                return "0"
            return "1"
        if command == "DEL":
            if entry is None:
                return "0"
            self.change([["delete", key]])
            return "1"
        if command == "EXPIRE":
            seconds = int(args[1])
            if entry is None:
                return "0"
            if seconds <= 0:
                self.change([["delete", key]])
            else:
                self.put(key, entry[1], entry[2], time.time() + seconds)
            return "1"
        if command == "TTL":
            if entry is None:
                return "-2"
            if entry[3] is None:
                return "-1"
            return str(max(0, math.ceil(entry[3] - time.time())))
        if entry is not None and entry[1] != "string":
            raise ValueError("wrong type")
        value = 0
        deadline = None
        if entry is not None:
            value = int(entry[2])
            deadline = entry[3]

        if command == "INCR":
            value += 1
        else:
            value -= 1
        self.put(key, "string", str(value), deadline)
        return str(value)

    def hash_command(self, command, args):
        if command == "HSET":
            require(args, 3)
        elif command == "HGET":
            require(args, 2)
        else:
            require(args, 1)
        key = args[0]
        fields, deadline = self.collection(key, "hash")
        if command == "HGETALL":
            result = []
            for pair in fields:
                result.append(pair[0])
                result.append(pair[1])
            return " ".join(result)
        field = args[1]
        for pair in fields:
            if pair[0] == field:
                if command == "HGET":
                    return pair[1]
                pair[1] = args[2]
                self.put(key, "hash", fields, deadline)
                return "0"
        if command == "HGET":
            return MISSING
        fields.append([field, args[2]])
        self.put(key, "hash", fields, deadline)
        return "1"

    def list_command(self, command, args):
        if command == "LRANGE":
            require(args, 3)
        elif command == "LPOP":
            require(args, 1)
        else:
            require(args, 2)

        key = args[0]
        values, deadline = self.collection(key, "list")

        if command == "LRANGE":
            start, stop = int(args[1]), int(args[2])
            length = len(values)
            if start < 0:
                start = max(0, length + start)
            if stop < 0:
                stop = length + stop
            if stop < 0 or start > stop:
                return ""
            return "\n".join(values[start:stop + 1])

        if command == "LPOP":
            if not values:
                return MISSING
            value = values.pop(0)
            if values:
                self.put(key, "list", values, deadline)
            else:
                self.change([["delete", key]])
            return value

        if command == "LPUSH":
            values.insert(0, args[1])
        else:
            values.append(args[1])

        self.put(key, "list", values, deadline)
        return str(len(values))


def require(args, count):
    if len(args) != count:
        raise ValueError("incorrect number of arguments")


def main():
    database = Database()
    for line in sys.stdin:
        if line.strip().upper() == "EXIT":
            break
        result = database.execute(line)
        if result is not None:
            print(result, flush=True)


if __name__ == "__main__":
    main()

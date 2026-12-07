"""Exercise the key-value store through its command-line interface."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

PROGRAM = Path(__file__).resolve().with_name("kvstore.py")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(TemporaryDirectory())

    def run_store(self, *commands):
        result = subprocess.run(
            [sys.executable, str(PROGRAM)],
            input="\n".join((*commands, "EXIT", "")),
            cwd=self.folder,
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
        )
        return result.stdout.splitlines()

    def test_write_and_delete_survive_restart(self):
        self.assertEqual(self.run_store("SET color blue"), ["OK"])
        self.assertEqual(self.run_store("GET color", "DEL color"), ["blue", "1"])
        self.assertEqual(self.run_store("EXISTS color"), ["0"])

    def test_transaction_abort_and_commit(self):
        self.assertEqual(
            self.run_store("BEGIN", "SET key temporary", "ABORT", "GET key"),
            ["OK", "OK", "OK", ""],
        )
        self.assertEqual(
            self.run_store("BEGIN", "SET key saved", "COMMIT"),
            ["OK", "OK", "OK"],
        )
        self.assertEqual(self.run_store("GET key"), ["saved"])

    def test_list_pops_survive_restart(self):
        self.assertEqual(
            self.run_store("RPUSH items middle", "LPUSH items first", "RPUSH items last"),
            ["1", "2", "3"],
        )
        self.assertEqual(self.run_store("LPOP items", "RPOP items"), ["first", "last"])
        self.assertEqual(
            self.run_store("LRANGE items 0 -1", "LPOP items", "LPOP items", "EXISTS items"),
            ["middle", "END", "middle", "", "0"],
        )


if __name__ == "__main__":
    unittest.main()

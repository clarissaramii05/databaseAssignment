import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from main import Database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "data.db"
        self.db = Database(self.path)

    def check(self, command, expected):
        self.assertEqual(self.db.execute(command), expected)

    def test_set_get_overwrite(self):
        self.check("SET course Networking", "OK")
        self.check("GET course", "Networking")
        self.check("SET course Capstone", "OK")
        self.check("GET course", "Capstone")
        self.check("GET classroom", "(nil)")
        self.assertTrue(self.path.exists())

    def test_restart_append_only(self):
        self.check("SET drink matcha", "OK")
        original = self.path.read_bytes()
        self.check("SET drink coffee", "OK")
        self.assertTrue(self.path.read_bytes().startswith(original))
        self.db = Database(self.path)
        self.check("GET drink", "coffee")

    def test_delete_exists(self):
        self.check("SET homework completed", "OK")
        self.check("EXISTS homework", "1")
        self.check("DEL homework", "1")
        self.check("EXISTS homework", "0")
        self.db = Database(self.path)
        self.check("GET homework", "(nil)")

    def test_multiple_and_range(self):
        self.check("MSET science 90 english 88 math 95", "OK")
        self.check("MGET english math science", "88 95 90")
        self.check("RANGE english math", "english math")

    def test_expiration(self):
        self.check("SET parkingpass active", "OK")
        self.check("TTL parkingpass", "-1")
        self.check("EXPIRE parkingpass 1", "1")
        self.check("TTL parkingpass", "1")
        time.sleep(1.05)
        self.db = Database(self.path)
        self.check("GET parkingpass", "(nil)")
        self.check("TTL parkingpass", "-2")

    def test_transactions(self):
        self.check("SET semester spring", "OK")
        self.check("BEGIN", "OK")
        self.check("SET semester summer", "OK")

        saved_db = Database(self.path)
        self.assertEqual(saved_db.execute("GET semester"), "spring")

        self.check("ABORT", "OK")
        self.check("GET semester", "spring")
        self.check("BEGIN", "OK")
        self.check("SET semester fall", "OK")
        self.check("COMMIT", "OK")
        self.db = Database(self.path)
        self.check("GET semester", "fall")

    def test_hash(self):
        self.check("HSET student major Biology", "1")
        self.check("HSET student year 2027", "1")
        self.check("HSET student major CS", "0")
        self.db = Database(self.path)
        self.check("HGET student major", "CS")
        self.check("HGETALL student", "major CS year 2027")

    def test_lists(self):
        self.check("RPUSH playlist Rush", "1")
        self.check("LPUSH playlist Tonight", "2")
        self.check("RPUSH playlist Hello", "3")
        self.db = Database(self.path)
        self.check("LRANGE playlist 0 -1", "Tonight Rush Hello")
        self.check("LRANGE playlist 1 2", "Rush Hello")

    def test_counter_and_flush(self):
        self.check("INCR assignments", "1")
        self.check("INCR assignments", "2")
        self.check("DECR assignments", "1")
        self.check("FLUSHDB", "OK")
        self.db = Database(self.path)
        self.check("GET assignments", "(nil)")

    def test_cli(self):
        script = Path(__file__).resolve().with_name("main.py")

        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=self.temp.name,
            input="SET mascot eagle\nGET mascot\nEXIT\n",
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
        )

        self.assertEqual(result.stdout.splitlines(), ["OK", "eagle"])


if __name__ == "__main__":
    unittest.main()
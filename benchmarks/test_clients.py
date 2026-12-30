"""Regression checks for independent Digest clients in the mixed benchmark."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import run


class MixedClients(unittest.TestCase):
    def test_independent_workers(self):
        args = SimpleNamespace(server="blood-dav", binary=Path(sys.argv[1]).resolve(), adapter=None)
        for mode in ("disk", "memory"):
            with self.subTest(mode=mode):
                sample = {"latencies_ms": {}}
                with run.server(args, mode, sample, clients=32) as first:
                    clients = [first.worker(i) for i in range(32)]
                    self.assertEqual(len({client.auth.nonce for client in clients}), 32)
                    self.assertTrue(all(client.lock is first.lock for client in clients))
                    run.mixed(first, dict(clients=32, rounds=2))
                    self.assertTrue(all(client.auth.count == 9 for client in clients))
                self.assertEqual(sample["exit"], 0)
                self.assertEqual(len(sample["latencies_ms"]["write"]), 64)
                self.assertEqual(len(sample["latencies_ms"]["read"]), 192)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)

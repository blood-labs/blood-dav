"""Self-contained checks for the release comparison and report calculations."""
import itertools
import unittest
from unittest.mock import patch

import large_roots
import paired


def sample(value):
    row = dict.fromkeys(paired.PHASES, value)
    methods = {name: [value] * count for name, count in paired.METHODS.items()}
    return dict(row, result="ok", requests=42, exit=0, port_released=True,
                forced_stop=False, methods_ms=methods)


class Comparison(unittest.TestCase):
    def test_only_typed_puts_add_a_content_type(self):
        client = paired.Client(0)
        with patch.object(paired.ci.Client, "request") as request:
            client.request("PUT", "/name", b"body")
            request.assert_called_with("PUT", "/name", b"body")
            client.typed = True
            client.request("PUT", "/name", b"body")
            request.assert_called_with("PUT", "/name", b"body", **{"Content-Type": "text/plain"})
            client.request("GET", "/name")
            request.assert_called_with("GET", "/name")
            client.request("PROPFIND", "/", **{"Content-Type": "application/xml"})
            request.assert_called_with("PROPFIND", "/", **{"Content-Type": "application/xml"})

    def test_order_balances_every_position(self):
        names = ["v0.5.0", "v0.6.0", "candidate"]
        order = list(paired.orders(names, 36))
        self.assertEqual(order, list(paired.orders(names, 36)))
        for start in range(0, 36, 6):
            self.assertCountEqual(order[start:start + 6], itertools.permutations(names))
        with self.assertRaises(ValueError):
            list(paired.orders(names, 5))

    def test_deltas_are_paired_before_computing_percentiles(self):
        results = {}
        for name, times in (("v0.5.0", [1, 10, 20, 5]), ("candidate", [2, 7, 18, 9])):
            results[name] = dict(samples=[sample(v) for v in times],
                                 validators=dict(sample(0), passed=True))
        summary = paired.compare(results, 4)
        delta = summary["v0.5.0"]["candidate_minus_reference_ms"]["work_ms"]
        self.assertEqual(delta, dict(p50=-2, p95=4, p99=4, candidate_faster=2))
        self.assertEqual(summary["candidate"]["GET_404_ms"]["p95"], 18)
        with self.assertRaises(ValueError):
            paired.compare(results, 5)
        results["candidate"]["validators"]["passed"] = False
        with self.assertRaises(ValueError):
            paired.compare(results, 4)

    def test_reject_partial_or_invalid_measurements(self):
        for key, value in (("requests", 41), ("result", "failed"), ("exit", 1),
                           ("port_released", False), ("forced_stop", True),
                           ("total_ms", -1), ("cpu_ms", float("nan")), ("methods_ms", {})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                paired.summarize([{**sample(1), key: value}])


def pairs(small, large, count=12):
    return [{"empty": {"edit_ms": small}, "large": {"edit_ms": large}} for _ in range(count)]


class Scaling(unittest.TestCase):
    def test_only_flag_sustained_additional_cost(self):
        baseline = pairs(1, 2)
        for rows in (pairs(1, 2.01), pairs(2, 3), pairs(1, 2, 11) + pairs(1, 99, 1)):
            self.assertFalse(large_roots.compare(baseline, rows, "edit_ms")["review"])
        result = large_roots.compare(baseline, pairs(1, 4), "edit_ms")
        self.assertTrue(result["review"])
        self.assertEqual(result["hits"], 12)
        self.assertEqual(result["extra_growth_ms"]["p50"], 2)

    def test_require_enough_complete_pairs(self):
        short = large_roots.compare(pairs(1, 2, 6), pairs(1, 4, 6), "edit_ms")
        self.assertFalse(short["review"])
        with self.assertRaises(ValueError):
            large_roots.summarize({"candidate": []}, 12)
        with self.assertRaises(ValueError):
            large_roots.summarize({"candidate": [{"empty": {"result": "failed"}}]}, 1)


if __name__ == "__main__":
    unittest.main()

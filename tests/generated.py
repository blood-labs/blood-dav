"""Model-check bounded sequences on a real loopback server with a fixed seed."""
from random import Random
import sys
import tempfile
import unittest
from urllib.parse import quote, unquote
import xml.etree.ElementTree as ET

from files import Server
from loopback import DAV


class Operations:
    def test_generated_tree(self):
        seed = 4918
        rng = Random(seed)
        names = ["/alpha", "/a b", "/%25", "/#1", "/snow-雪"]
        model = {}
        # Cycle through every verb, varying order, names, sizes and overwrites.
        verbs = ["PUT", "PUT", "COPY", "MOVE", "DELETE", "CREATE"]
        for cycle in range(8):
            rng.shuffle(verbs)
            for i, verb in enumerate(verbs):
                src, dst = rng.sample(names, 2)
                overwrite = rng.choice([True, False])
                step = cycle * len(verbs) + i
                with self.subTest(seed=seed, step=step, verb=verb, src=src, dst=dst, overwrite=overwrite):
                    if verb in ("PUT", "CREATE"):
                        data = rng.randbytes(rng.choice([0, 1, 32, 513]))
                        if verb == "CREATE" and src in model:
                            self.expect(412, "PUT", quote(src), data, **{"If-None-Match": "*"})
                        else:
                            headers = {"If-None-Match": "*"} if verb == "CREATE" else {}
                            self.expect(204 if src in model else 201, "PUT", quote(src), data, **headers)
                            model[src] = data
                    elif verb == "DELETE":
                        self.expect(204 if src in model else 404, "DELETE", quote(src))
                        model.pop(src, None)
                    else:
                        expected = (404 if src not in model else 201 if dst not in model
                                    else 204 if overwrite else 412)
                        self.expect(expected, verb, quote(src), Destination=quote(dst),
                                    Overwrite="T" if overwrite else "F")
                        if expected in (201, 204):
                            model[dst] = model[src]
                            if verb == "MOVE":
                                del model[src]
                    _, xml = self.expect(207, "PROPFIND", "/", Depth="1")
                    paths = [unquote(row.findtext(DAV + "href"))
                             for row in ET.fromstring(xml).findall(DAV + "response")]
                    self.assertCountEqual(paths, ["/", *model])
                    for name, expected in model.items():
                        self.assertEqual(self.expect(200, "GET", quote(name))[1], expected, name)


class Memory(Operations, Server):
    pass


class Disk(Operations, Server):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.arguments = [temp.name]
        super().setUp()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)

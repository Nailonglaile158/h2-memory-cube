import unittest
from dataclasses import replace

from memory_cube import Archive, digest
from scenarios import story
from experiment import pages


class TestCube(unittest.TestCase):
    def setUp(self):
        self.docs, self.q = story(0)
        self.first, self.next, self.last = self.docs
        self.page, self.cursor = self.first.deliver("reader", self.q[0])

    def test_incremental_delivery_and_late_recall(self):
        self.assertEqual("ABCF", "".join(self.page))
        two, cursor = self.next.deliver("reader", self.q[1], cursor=self.cursor)
        self.assertEqual(["I"], list(two))
        final, after = self.last.deliver("reader", self.q[2], cursor=cursor)
        self.assertEqual("DEL", "".join(final))
        self.assertIn("青竹", final["E"])
        self.assertEqual({}, self.last.deliver("reader", self.q[2], cursor=after)[0])

    def test_different_reader_cannot_reuse_cursor(self):
        with self.assertRaises(ValueError):
            self.next.deliver("new", self.q[1], cursor=self.cursor)
        new, _ = self.next.deliver("new", self.q[1])
        self.assertEqual("ABCFI", "".join(new))

    def test_changed_earlier_record(self):
        edited = Archive(self.first.stream, self.first.lines[:-1] + ("我：现在撤销。",))
        with self.assertRaises(ValueError):
            edited.deliver("reader", self.q[0], cursor=self.cursor)

    def test_reordered_truncated_and_duplicate_records(self):
        blob = self.first.snapshot()
        wrong = Archive(self.first.stream, self.first.lines[:1]+self.first.lines[:0:-1])
        for bad in (blob[:-1], wrong.snapshot(), self.first.extend(self.first.lines[-1]).snapshot()):
            with self.assertRaises(ValueError):
                Archive.restore(bad, digest(blob), self.first.stream)

    def test_preserve_intentional_repetition(self):
        one = Archive("rain", ("我：等待。", "我：继续。", "我：等待。"))
        self.assertEqual(one.lines, tuple(one.deliver("test", "", "F")[0].values()))

    def test_wrong_case_and_mode(self):
        b = self.last.snapshot()
        with self.assertRaises(ValueError):
            Archive.restore(b, digest(b), "unrelated")
        with self.assertRaises(ValueError):
            self.last.deliver("reader", self.q[2], "F", self.cursor)

    def test_explicit_topic_and_valid_indices(self):
        with self.assertRaises(ValueError):
            self.first.deliver("reader", "继续")
        for ids in ((0, 0), (-1,), (99,)):
            with self.assertRaises(ValueError):
                self.first.deliver("reader", self.q[0], cursor=replace(self.cursor, seen=ids))

    def test_roundtrip(self):
        for i in range(8):
            docs, questions = story(i)
            for d in docs:
                b = d.snapshot()
                self.assertEqual(Archive.restore(b, digest(b), d.stream), d)

    def test_input_limits(self):
        for lines in [(), ("你：测试",), ("我：",), ("我：a\nb",), ("我：a",)*27]:
            with self.assertRaises(ValueError):
                Archive("example", lines)

    def test_same_window_matches_handoff(self):
        records = list(pages())
        self.assertEqual(88, len(records))
        for i in range(8):
            for mode in ("F", "X"):
                collected = {}
                streams = set()
                for r in records:
                    if r["case"] == i and r["mode"] == mode:
                        streams.add(r["reader"])
                        if r["handoff"]:
                            self.assertEqual(collected, r["lines"])
                        else:
                            self.assertFalse(set(collected) & set(r["lines"]))
                            collected.update(r["lines"])
                self.assertEqual(2, len(streams))


if __name__ == "__main__":
    unittest.main()

"""Reproduce all pages offline. Running this module prints aggregate sizes only."""
from memory_cube import Archive, digest
from scenarios import CASES, story


def pages():
    for i in range(len(CASES)):
        archives, questions = story(i)
        for offset, mode in enumerate(("F", "S", "X", "F", "X")):
            reader = (i + offset) % 8
            handoff = offset >= 3
            cursor = None
            for step, (doc, query) in enumerate(zip(archives, questions)):
                if handoff and step != 2:
                    continue
                if handoff:
                    blob = doc.snapshot()
                    doc = Archive.restore(blob, digest(blob), doc.stream)
                lines, cursor = doc.deliver(reader+1, query, mode, cursor)
                yield dict(case=i, step=step, reader=reader, mode=mode, handoff=handoff,
                           lines=lines, question=query, stored=len(doc.snapshot()))


def render(item):
    kind = "接手" if item["handoff"] else "原窗"
    header = f"{kind} · {CASES[item['case']][0]}\n"
    body = "".join(f"{k} {v}\n" for k, v in item["lines"].items())
    return header + body + item["question"] + "\n"


if __name__ == "__main__":
    from collections import Counter
    totals = Counter()
    for item in pages():
        key = ("handoff" if item["handoff"] else "ongoing", item["mode"])
        totals[key] += len(render(item).encode("utf-8"))
    for key, amount in sorted(totals.items()):
        print(*key, amount, "UTF-8 bytes")

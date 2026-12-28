"""Small, offline reference implementation for a topic-labelled text stream.

Snapshots are exact, ordered text records. A delivery cursor belongs to one
reader and one stream. A different reader starts with no cursor.
"""
import hashlib
import json
import re
from dataclasses import dataclass


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def titles(text):
    return set(re.findall(r"《([^《》]+)》", text))


@dataclass(frozen=True)
class Cursor:
    reader: str
    stream: str
    mode: str
    count: int
    anchor: str
    seen: tuple


@dataclass(frozen=True)
class Archive:
    stream: str
    lines: tuple

    def __post_init__(self):
        if not isinstance(self.stream, str) or not self.stream.strip():
            raise ValueError("missing stream")
        if not isinstance(self.lines, tuple) or not self.lines:
            raise ValueError("empty or mutable transcript")
        if len(self.lines) > 26:
            raise ValueError("this small demo supports at most 26 records")
        for line in self.lines:
            if (not isinstance(line, str) or not line.startswith(("我：", "你："))
                    or len(line.splitlines()) != 1 or not line[2:].strip()
                    or line != line.rstrip("\r\n")):
                raise ValueError("expected one labelled nonempty line")
        if not self.lines[0].startswith("我："):
            raise ValueError("missing opening user turn")

    def snapshot(self):
        return encode({"version": 1, "stream": self.stream, "lines": self.lines})

    @classmethod
    def restore(cls, blob, expected, stream):
        # The caller must retain the expected digest separately.
        if digest(blob) != expected:
            raise ValueError("snapshot mismatch")
        d = json.loads(blob)
        if not isinstance(d, dict) or not isinstance(d.get("lines"), list):
            raise ValueError("invalid format")
        obj = cls(stream, tuple(d["lines"]))
        if obj.snapshot() != blob:
            raise ValueError("different stream or noncanonical snapshot")
        return obj

    def extend(self, *lines):
        return Archive(self.stream, self.lines + tuple(lines))

    def deliver(self, reader, question, mode="X", cursor=None):
        """Return a page and a proposed cursor. Commit it only after delivery."""
        if not reader or mode not in ("F", "S", "X"):
            raise ValueError("invalid reader or mode")
        seen = set()
        if cursor is not None:
            if ((cursor.reader, cursor.stream, cursor.mode) !=
                    (reader, self.stream, mode) or not 0 < cursor.count <= len(self.lines)):
                raise ValueError("cursor mismatch")
            previous = Archive(self.stream, self.lines[:cursor.count])
            if digest(previous.snapshot()) != cursor.anchor:
                raise ValueError("not an append-only history")
            seen.update(cursor.seen)
            if tuple(sorted(seen)) != cursor.seen or not seen <= set(range(cursor.count)):
                raise ValueError("invalid cursor indices")
        focus = titles(question)
        if mode == "X" and not focus:
            raise ValueError("explicit topic needed")
        groups = []
        for i, line in enumerate(self.lines):
            if line.startswith("我："):
                groups.append([])
            groups[-1].append(i)
        data = {}
        for group in groups:
            topics = titles(self.lines[group[0]])
            mentioned = set().union(*(titles(self.lines[i]) for i in group))
            if mode == "X" and topics and not (focus & mentioned):
                continue
            for i in group:
                if i in seen:
                    continue
                text = self.lines[i]
                if mode == "S" and text.startswith("你："):
                    parts = re.split(r"(?<=[。！？])", text[2:].strip())
                    text = "你：" + next(x for x in reversed(parts) if x)
                data[chr(65+i)] = text
                seen.add(i)
        return data, Cursor(reader, self.stream, mode, len(self.lines),
                            digest(self.snapshot()), tuple(sorted(seen)))

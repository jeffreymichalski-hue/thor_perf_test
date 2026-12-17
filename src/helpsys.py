"""The help of the Thor Stress Test Monitor: the documents read into topics, with a contents list and full-text search. A small
version of AxonDrive's help system (src/helpsys.py there), reading the same kind of sources so the two can be merged.

The sources are the markdown files listed in help/contents.json: the help topics under help/ and the user guide under
documentation/ (read where it is, so the guide has one copy). Each file is a book; its "##" headings are its chapters; deeper
headings stay inside their chapter. No Tk here: tested headless (simulation/test_help.py); gui_help.py draws it.
"""
import json
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional

from . import mdparse

MANIFEST = os.path.join("help", "contents.json")


def project_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "topic"


@dataclass
class Topic:
    id: str
    title: str
    level: int                      # 0 a book, 1 a chapter (##)
    parent: Optional[str]
    blocks: list = field(default_factory=list)       # the topic's blocks, without its own heading
    text: str = ""                  # plain text, for search
    source: str = ""                # the file it came from (images are found beside it)


class Help:
    def __init__(self, root=None):
        self.root = root or project_root()
        self.topics: List[Topic] = []
        self.missing: List[str] = []
        self._load()

    def _load(self):
        try:
            with open(os.path.join(self.root, MANIFEST)) as f:
                books = [b["file"] for b in json.load(f).get("books", []) if b.get("file")]
        except (OSError, ValueError, KeyError, TypeError):
            books = []
        for rel in books:
            path = os.path.join(self.root, rel)
            try:
                with open(path, encoding="utf-8") as f:
                    blocks = mdparse.parse(f.read())
            except OSError:
                self.missing.append(rel)
                continue
            base = slug(os.path.splitext(os.path.basename(rel))[0])
            book = Topic(base, os.path.basename(rel), 0, None, source=path)
            self.topics.append(book)
            cur = book
            for b in blocks:
                if b[0] == "h" and b[1] == 1 and cur is book and not book.blocks:
                    book.title = mdparse.plain(b[2])
                elif b[0] == "h" and b[1] == 2:
                    title = mdparse.plain(b[2])
                    cur = Topic("%s/%s" % (base, slug(title)), title, 1, book.id, source=path)
                    self.topics.append(cur)
                else:
                    cur.blocks.append(b)
        for t in self.topics:
            t.text = mdparse.blocks_text(t.blocks)

    def get(self, tid):
        return next((t for t in self.topics if t.id == tid), None)

    def find(self, title):
        """The first topic whose title matches (case ignored), for the F1 key and links by name."""
        want = title.strip().lower()
        return next((t for t in self.topics if t.title.lower() == want), None)

    def search(self, query):
        """The topics holding every word of the query, best first: [(topic, score)]. A word in a title counts ten times."""
        words = [w for w in re.findall(r"[\w.+-]+", query.lower()) if w]
        if not words:
            return []
        out = []
        for t in self.topics:
            title, text = t.title.lower(), t.text.lower()
            counts = [10 * title.count(w) + text.count(w) for w in words]
            if all(counts):
                out.append((t, sum(counts)))
        return sorted(out, key=lambda p: -p[1])

    def images(self):
        """Every picture the topics show: [(topic id, absolute path)] (the test checks each exists)."""
        out = []
        for t in self.topics:
            for b in t.blocks:
                if b[0] == "img":
                    out.append((t.id, os.path.normpath(os.path.join(os.path.dirname(t.source), b[2]))))
        return out

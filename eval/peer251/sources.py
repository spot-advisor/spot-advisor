"""Freeze first-party pages and serve a local, searchable snapshot with checkable citations."""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import gzip
import hashlib
import json
import math
import re
import urllib.request
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

BANK = Path(__file__).parent
CACHE = BANK.parents[1] / "eval/runs/peer251/sources"
USER_AGENT = "SpotAdvisorResearch/2.5.1 (reproducible documentation lookup)"
BLOCKS = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "li",
    "pre",
    "dt",
    "dd",
    "tr",
    "div",
    "section",
    "br",
}
STOP = set("a an as at by for from in is of on or the to with".split())


def cases():
    with (BANK / "lookup.tsv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.ignored = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "svg", "noscript"}:
            self.ignored.append(tag)
        if tag in BLOCKS and not self.ignored:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.ignored and self.ignored[-1] == tag:
            self.ignored.pop()
        if tag in BLOCKS and not self.ignored:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def snapshot(case, folder):
    path = folder / (case["family"] + ".html.gz")
    if path.exists():
        raw = gzip.decompress(path.read_bytes())
    else:
        req = urllib.request.Request(case["url"], headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as result:
            if result.status != 200:
                raise ValueError("Source unavailable")
            raw = result.read(14_000_001)
        if len(raw) > 14_000_000:
            raise ValueError("Oversized source")
        path.write_bytes(gzip.compress(raw, mtime=0))
    parser = Text()
    parser.feed(raw.decode("utf-8", errors="replace"))
    chunks, current = [], ""
    for line in "".join(parser.parts).splitlines():
        line = " ".join(line.split())
        if not line:
            continue
        if len(current) + len(line) > 850 and current:
            chunks.append(current)
            current = ""
        if len(line) > 1800:
            pieces = [line[i : i + 1200] for i in range(0, len(line), 1200)]
            chunks.extend(pieces)
        else:
            current += (" " if current else "") + line
    if current:
        chunks.append(current)
    if not chunks or not any(case["answer"].casefold() in s.casefold() for s in chunks):
        raise ValueError(
            "Frozen first-party page does not contain the reference answer"
        )
    meta = {
        "family": case["family"],
        "url": case["url"],
        "sha256": hashlib.sha256(raw).hexdigest(),
        "chunks": len(chunks),
    }
    (folder / (case["family"] + ".json")).write_text(
        json.dumps({**meta, "passages": chunks}, ensure_ascii=False), encoding="utf-8"
    )
    return meta


def terms(value):
    return [
        s
        for s in re.findall(r"[\w.:-]+", value.casefold())
        if len(s) > 1 and s not in STOP
    ]


class Index:
    def __init__(self, documents):
        self.documents = {}
        self.passages = []
        self.df = Counter()
        for doc in documents:
            self.documents[doc["url"]] = doc
            for i, passage in enumerate(doc["passages"]):
                freq = Counter(terms(passage))
                self.df.update(freq.keys())
                self.passages.append((doc["url"], i, freq, max(1, sum(freq.values()))))

    def search(self, query):
        words = set(terms(query))
        hits = []
        n = len(self.passages)
        for url, i, freq, length in self.passages:
            score = sum(
                math.log((n + 1) / (self.df[w] + 1))
                * freq[w]
                / (freq[w] + 0.9 + length / 130)
                for w in words
                if freq[w]
            )
            if score:
                hits.append((score, url, i))
        return [
            {"url": u, "passage": i, "snippet": self.documents[u]["passages"][i][:190]}
            for _, u, i in sorted(hits, reverse=True)[:6]
        ]

    def open(self, url, passage):
        if (
            url not in self.documents
            or type(passage) is not int
            or not 0 <= passage < len(self.documents[url]["passages"])
        ):
            raise ValueError("Unknown source or passage")
        return self.documents[url]["passages"][passage]


def verify(case, result, opened):
    url, passage = result.get("url"), result.get("passage")
    if not isinstance(url, str) or type(passage) is not int:
        return False
    text = opened.get((url, passage), "")
    answer, quote = result.get("answer"), result.get("quote")
    return (
        url == case["url"]
        and isinstance(answer, str)
        and isinstance(quote, str)
        and 12 <= len(quote) <= 420
        and quote in text
        and answer.strip().casefold() == case["answer"].casefold()
        and case["answer"].casefold() in quote.casefold()
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=CACHE)
    p.add_argument("--manifest", type=Path, required=True)
    a = p.parse_args()
    a.folder.mkdir(parents=True, exist_ok=True)
    records = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as workers:
        calls = {workers.submit(snapshot, c, a.folder): c for c in cases()}
        for job in concurrent.futures.as_completed(calls):
            c = calls[job]
            try:
                records.append(job.result())
            except Exception as exc:
                records.append(
                    {"family": c["family"], "url": c["url"], "error": str(exc)}
                )
    a.manifest.write_text(
        json.dumps(sorted(records, key=lambda r: r["family"]), indent=2) + "\n",
        encoding="utf-8",
    )
    failures = [r for r in records if "error" in r]
    print(f"{len(records) - len(failures)}/{len(records)} source snapshots verified")
    for row in failures:
        print(row["family"], row["error"])
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())

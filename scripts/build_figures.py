"""Build the word list behind "no picture of a person, an animal or a god"
(backend/sinaah/figures.py) from Open English WordNet 2025.

Open English WordNet (CC BY 4.0, built on the Princeton WordNet 3.0 licence) is read
as data: gzip + ``xml.etree`` iterparse, nothing imported from it, the file pinned by
SHA-256. Give the file's path in a folder outside the repository and run with
``python3 -I``:

    python3 -I scripts/build_figures.py --source /tmp/oewn/english-wordnet-2025.xml.gz
    python3 -I scripts/build_figures.py --source ... --check   # fails if a rebuild differs

Every noun lemma is listed under the kinds it falls under, by the hypernym links
(a synset and everything below it):

* ``person``  : person.n.01 and everything below it, and every synset of WordNet's
  "noun.person" file (a lawyer, a child, a worker, a mascot's "character");
* ``animal``  : animal.n.01 (a mammal, a bird, a fish, an insect, a species); plants,
  fungi and microorganisms are not under it, so they are never listed;
* (people, crowd, family, mob and audience, the group words, join ``person``);
* ``being``   : spiritual being, imaginary being, mythical being, deity, angel, god,
  idol (a graven image), ghost;
* ``figure``  : a doll, figurine, statue, puppet, mannequin or effigy (a made likeness).

Each kind has two lists: ``first`` (the lemma's first, most common sense is below the
root) and ``later`` (only a later sense is), so that "mouse" (rodent first, device
later) and "crane" (machine first, bird later) can be read either way. Which way
decides is measured, not assumed (docs/files.md).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "backend" / "sinaah" / "data" / "figures.json.gz"
VERSION = "2025"
SHA256 = "9ca6d1dcb75f822fdd66617f7d9da48142ace38dd544d6ad5e2feca1674ad3fe"

# Roots by synset id (noun.Tops and noun.person synsets), or by a lemma whose first
# sense is the root (the made likenesses).
ROOTS: dict[str, list[str]] = {
    "person": ["oewn-00007846-n"],
    "animal": ["oewn-00015568-n"],
    "being": [
        "oewn-09527267-n",  # spiritual being
        "oewn-09506868-n",  # imaginary being
        "oewn-09507794-n",  # mythical being
        "oewn-09528550-n",  # deity
        "oewn-09562026-n",  # angel
        "oewn-10152827-n",  # god
        "oewn-03565341-n",  # idol, graven image
        "oewn-09569105-n",  # ghost
    ],
}
# Groups of people sit under "group" in WordNet, not under person; these lemmas (and only
# these, not what is below them: a "community" or a "house" is not a figure) are people.
GROUP_LEMMAS = ["people", "crowd", "family", "mob", "audience"]
LIKENESS_LEMMAS = ["doll", "figurine", "statue", "puppet", "mannequin", "effigy"]


def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def derive(handle) -> dict:
    """The derived lists from a WN-LMF file (a binary file object, plain XML)."""
    entries: list[tuple[str, list[str]]] = []  # (written form, synset ids in sense order)
    person_file: set[str] = set()  # synsets of the "noun.person" lexicographer file
    children: dict[str, list[str]] = {}
    for _event, element in ET.iterparse(handle, events=("end",)):  # noqa: S314 - the file is pinned by SHA-256
        name = _tag(element)
        if name == "LexicalEntry":
            lemma = next((c for c in element if _tag(c) == "Lemma"), None)
            if lemma is not None and lemma.get("partOfSpeech") == "n":
                ids = [s.get("synset") or "" for s in element if _tag(s) == "Sense"]
                entries.append((lemma.get("writtenForm") or "", [i for i in ids if i]))
            element.clear()
        elif name == "Synset":
            if element.get("partOfSpeech") == "n":
                if element.get("lexfile") == "noun.person":
                    person_file.add(element.get("id") or "")
                for relation in element:
                    if _tag(relation) == "SynsetRelation" and relation.get("relType") == "hyponym":
                        children.setdefault(element.get("id") or "", []).append(
                            relation.get("target") or ""
                        )
            element.clear()
    # An entry written in lower case comes before one with capitals ("lion" before the
    # sign "Lion"), so a lemma's senses stay in WordNet's order of use.
    senses: dict[str, list[str]] = {}
    for form, ids in sorted(entries, key=lambda e: e[0] != e[0].lower()):
        senses.setdefault(form.lower(), []).extend(ids)
    roots = {kind: list(ids) for kind, ids in ROOTS.items()}
    roots["figure"] = [senses[w][0] for w in LIKENESS_LEMMAS if senses.get(w)]
    below: dict[str, set[str]] = {}
    for kind, starts in roots.items():
        seen: set[str] = set()
        stack = list(starts)
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(children.get(current, ()))
        if kind == "person":
            # Many people (a worker, a teacher) hang under "causal agent", not under
            # person.n.01; the lexicographer file "noun.person" holds them all.
            seen |= person_file
        below[kind] = seen
    lists: dict[str, dict[str, list[str]]] = {}
    for kind, within in below.items():
        first: list[str] = []
        later: list[str] = []
        for word, ids in senses.items():
            if not word or not ids:
                continue
            if ids[0] in within:
                first.append(word)
            elif any(i in within for i in ids[1:]):
                later.append(word)
        if kind == "person":
            first += [w for w in GROUP_LEMMAS if w in senses and w not in first]
            later = [w for w in later if w not in first]
        lists[kind] = {"first": sorted(first), "later": sorted(later)}
    return {
        "format": "mizan-figures/1",
        "source": {
            "name": "Open English WordNet",
            "version": VERSION,
            "sha256": SHA256,
            "licence": "CC BY 4.0 (with the Princeton WordNet licence)",
            "url": "https://github.com/globalwordnet/english-wordnet",
        },
        "roots": roots,
        "kinds": lists,
    }


def encode(derived: dict) -> bytes:
    text = json.dumps(derived, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as out:
        out.write(text.encode("utf-8"))
    return buffer.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="english-wordnet-2025.xml.gz")
    parser.add_argument("--check", action="store_true", help="fail if a rebuild differs")
    args = parser.parse_args()
    raw = Path(args.source).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        print("the source is not the pinned Open English WordNet 2025 file", file=sys.stderr)
        return 2
    with gzip.open(io.BytesIO(raw)) as handle:
        built = encode(derive(handle))
    if args.check:
        if not OUT.exists() or OUT.read_bytes() != built:
            print("figures.json.gz differs from a rebuild")
            return 1
        print("figures.json.gz matches a rebuild from the pinned source")
        return 0
    OUT.write_bytes(built)
    data = json.loads(gzip.decompress(built))
    for kind, both in data["kinds"].items():
        print(kind, len(both["first"]), len(both["later"]))
    print(f"{len(built)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

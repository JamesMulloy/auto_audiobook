"""Whole-word, longest-first matching for dictionaries of thousands of entries."""

from unicodedata import category, normalize

import ahocorasick


def _fold(text):
    return normalize("NFD", normalize("NFD", text).casefold()).replace("’", "'")


def _boundaries(text, folded):
    # Decomposition and case folding can expand a character but never shrink it.
    # Leave interior positions unmapped so a match cannot replace half of ß or é.
    if len(text) == len(folded):
        return range(len(text) + 1)
    offsets = [None] * (len(folded) + 1)
    offsets[0] = pos = 0
    for end, char in enumerate(text, 1):
        pos += 1 if char.isascii() else len(_fold(char))
        offsets[pos] = end
    return offsets


def _word(char):
    return char.isalnum() or char == "_" or category(char).startswith("M")


class Lexicon:
    def __init__(self, entries):
        self.index = ahocorasick.Automaton()
        for entry in entries:
            word = _fold(entry["word"])
            if not word:
                continue
            if word not in self.index:
                self.index.add_word(word, (len(word), []))
            self.index.get(word)[1].append(entry)
        if self.index:
            self.index.make_automaton()

    def matches(self, line):
        text = line["text"]
        if not self.index:
            return
        folded = _fold(text)
        offsets = _boundaries(text, folded)
        for last, (length, variants) in self.index.iter(folded):
            start, end = offsets[last + 1 - length], offsets[last + 1]
            if start is None or end is None:
                continue
            if start > 0 and _word(text[start - 1]) or end < len(text) and _word(text[end]):
                continue
            for entry in variants:
                if entry.get("actor") and entry["actor"] != line.get("speaker"):
                    continue
                if entry.get("line") and entry["line"] != line.get("id"):
                    continue
                yield (start, end, entry)
                break

    def apply(self, line, mesmer):
        text = line["text"]
        offset = 0
        parts = []
        ipa = {}
        for start, end, entry in sorted(self.matches(line), key=lambda span: (span[0], -span[1])):
            if start < offset:
                continue
            parts.append(text[offset:start])
            word = text[start:end]
            if mesmer and entry["ipa"]:
                ipa[word] = entry["ipa"].strip(" /[]")
                parts.append(word)
            else:
                parts.append(entry["fallback"] or word)
            offset = end
        parts.append(text[offset:])
        return "".join(parts), ipa

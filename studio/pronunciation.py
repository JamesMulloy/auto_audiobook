"""Whole-word, longest-first matching for dictionaries of thousands of entries."""

import ahocorasick


def _fold(text):
    result = text.lower()
    # Preserve offsets when a character expands during Unicode lowercasing.
    if len(result) == len(text):
        return result
    return "".join(char.lower()[0] for char in text)


def _word(char):
    return char.isalnum() or char == "_"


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
        for end, (length, variants) in self.index.iter(_fold(text)):
            start = end + 1 - length
            if start > 0 and _word(text[start - 1]) or end + 1 < len(text) and _word(text[end + 1]):
                continue
            for entry in variants:
                if entry.get("actor") and entry["actor"] != line.get("speaker"):
                    continue
                if entry.get("line") and entry["line"] != line.get("id"):
                    continue
                yield (start, end + 1, entry)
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

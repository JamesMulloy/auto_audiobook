"""Deterministic, offline script preparation. Source and speech are kept separate."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import chain, tee


@dataclass(slots=True)
class Block:
    text: str
    kind: str = ""
    issue: str = ""
    # A publication may have a new chapter without a printed heading.
    chapter: str = ""


MAX_SEGMENT = 260
MAX_TEXT = 16_000_000
MAX_SEGMENTS = 250_000

_NUMBER = (
    r"(?:\d{1,5}[a-z]?|[ivxlcdm]{1,10}|"
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    r"(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?)"
)
_HEADING = re.compile(
    rf"(?:chapter|part|book|act|canto|section|volume|chapitre|capítulo|kapitel|capitolo)\s+{_NUMBER}"
    r"|prologue|epilogue|introduction|preface|afterword|foreword|appendix(?:\s+\w)?|interlude",
    re.IGNORECASE,
)
_SUBTITLE = re.compile(r"(?:\s*[:.—–-]\s*.*|\s+[A-Z][^.!?]{0,90})")
_DIVIDER = re.compile(r"(?:[\s*•❦⁂✦✧·~=#_–—-]){3,}|[❦⁂✦✧]")
_BARE_NUMBER = re.compile(r"(?:\d{1,3}|[IVXLCDM]{1,8})\.?")
_STAGE = r"(?:\([^()\n]*\)|\[[^\]\n]*\])"
_INITIALS = re.compile(r"(?:[A-Z]\.\s*){1,3}")
_CUE_LABEL = rf"(?P<label>(?:(?:MR|MRS|MS|DR|PROF|CAPT)\.\s+)?[^:.\n()[\]]{{1,44}})(?:\s*{_STAGE})?"
_CUE = re.compile(_CUE_LABEL + r"(?P<separator>[:.])\s+(?P<speech>.+)", re.DOTALL | re.I)
_DIRECTION = re.compile(_STAGE + r"\s+(?=\S)")
_END = re.compile(r"""(?:(?<![.?!…])[.?!…]++(?:\s*+[’'”"»)\]])*+(?=\s|$)|[。？！]+[」』”’]*)""")
_ABBREV = re.compile(
    r"(?:\b(?:mr|mrs|ms|dr|jr|sr|st|prof|rev|gen|capt|lt|sgt|col|hon|etc|vs|e\.g|i\.e)|\b[A-Z])\.$",
    re.IGNORECASE,
)
_OPEN = {'"': '"', "“": "”", "'": "'", "‘": "’", "«": "»", "„": "“", "「": "」", "『": "』"}
_MARKS = re.compile("[" + "".join(_OPEN) + "".join(_OPEN.values()) + "]")
_ELISION = re.compile(r"['’](?:tis|twas|twere|twill|em|cause|til|round|bout|neath|tween|n)\b", re.I)
_SINGLE_BOUNDARY = re.compile(r"(?<!\w)'|'(?!\w)")
_INNER = re.compile(r"‘[^’\n]+’|«[^»\n]+»|“[^”\n]+”|(?<!\w)'[^'\n]+'(?!\w)")
_SPEECH = (
    r"said|says|say|asked|asks|answered|replied|replies|responded|retorted|told|"
    r"whispered|whispers|murmured|muttered|called|shouted|screamed|yelled|cried|"
    r"exclaimed|bellowed|roared|shrieked|sighed|snapped|commanded|ordered|"
    r"insisted|demanded|wondered|admitted|thought|thinks|laughed|chuckled|"
    r"added|continued|spoke|began|finished|interrupted|protested|promised|"
    r"warned|agreed|declared|suggested|repeated|pleaded|begged|explained|"
    r"gasped|hissed|growled|remarked|announced|inquired|dijo|preguntó|"
    r"respondió|dit|demanda|répondit|sagte|fragte|antwortete"
)
_NAME_PART = r"[A-ZÀ-ÖØ-ÞĀ-ŽΑ-ΩА-Я]\w*(?:['’-]\w+)*"
_NAME = rf"(?:(?:Mr|Miss|Mrs|Ms|Dr|Prof|Capt)\.\s+)?{_NAME_PART}(?:\s+{_NAME_PART}){{0,2}}"
_ADVERB = r"(?:(?i:quietly|loudly|softly|gently|slowly|suddenly|quickly|angrily|finally)\s+)?"
_SUBJECT = re.compile(
    rf"(?<![\w'’-])(?:(?i:then|but|and|finally|suddenly)[, ]+\s*)?"
    rf"(?P<name>{_NAME})[, ]+\s*{_ADVERB}(?P<verb>(?i:{_SPEECH}))\b"
)
_INVERSION = re.compile(rf"\b(?P<verb>(?i:{_SPEECH}))\s+{_ADVERB}(?P<name>{_NAME})\b")
_PRONOUN = re.compile(rf"\b(?:he|she|they|we|you|it)\s+{_ADVERB}(?P<verb>{_SPEECH})\b", re.I)
_UNNAMED = re.compile(
    rf"\b(?:everyone|everybody|someone|somebody|(?:the|an?)\s+[\w’-]+)\s+"
    rf"{_ADVERB}(?P<verb>{_SPEECH})\b",
    re.I,
)
_RECIPIENT = re.compile(rf"\s+(?P<to>to\s+)?(?:{_NAME}|him|her|them|me|us|you)\b")
_GAP = re.compile(r"[,.;:—–…\s-]*(?:\w+ly)?[,.;:—–…\s-]*")
_NOT_NAME = frozenset(
    [
        "i",
        "he",
        "she",
        "they",
        "it",
        "you",
        "we",
        "the",
        "a",
        "an",
        "and",
        "or",
        "but",
        "then",
        "finally",
        "suddenly",
        "as",
        "so",
        "this",
        "that",
        "all",
        "someone",
        "somebody",
        "one",
        "who",
        "what",
        "how",
        "nobody",
        "his",
        "her",
        "another",
        "where",
        "when",
        "yes",
        "no",
        "everyone",
        "everybody",
        "anyone",
        "anybody",
        "nothing",
        "something",
        "neither",
        "both",
        "my",
        "their",
        "our",
        "your",
        "its",
    ]
)
_THOUGHT = frozenset(("thought", "thinks", "wondered"))
_QUIET = frozenset(("whispered", "whispers", "murmured", "muttered", "hissed"))
_LOUD = frozenset(("shouted", "screamed", "yelled", "roared", "bellowed", "cried"))


def _cue(text: str, drama: bool) -> tuple[str, int] | None:
    # In "J. SMITH: Hello." only the colon separates the cue from speech.
    initials = _INITIALS.match(text) if drama else None
    match = _CUE.match(text, initials.end() if initials else 0)
    if not match or (initials and match["separator"] != ":"):
        return None
    label = match["label"].strip()
    if match["separator"] == "." and (not drama or not label.isupper() or len(label) == 1):
        return None
    if not drama and not label.isupper():
        return None
    if not label or not label[0].isalpha() or not all(c.isalnum() or c in " .'’-" for c in label):
        return None
    if label.casefold().split()[0] in {"act", "scene", "setting", "time", "place", "note"}:
        return None
    if label.casefold() in {"stage directions", "lights", "sound effects"}:
        return None
    if not label.isupper() and not re.fullmatch(_NAME, label):
        return None
    if initials:
        label = initials.group() + label
    start = match.start("speech")
    if drama and (direction := _DIRECTION.match(text, start)):
        start = direction.end()
    return label.title() if label.isupper() else label, start


def is_heading(text: str) -> bool:
    if len(text) > 120:
        return False
    heading = _HEADING.match(text)
    return bool(heading and (heading.end() == len(text) or _SUBTITLE.fullmatch(text[heading.end() :])))


def lines(text: str, *, numbered: bool = False) -> Iterable[Block]:
    """Keep every line, including blanks, so the source can be inspected later."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Require both numbers so a single "I" can never create a chapter.
    if numbered:
        numbered = any(
            re.search(rf"(?m)^{first}\.?$", text) and re.search(rf"(?m)^{second}\.?$", text)
            for first, second in (("1", "2"), ("I", "II"))
        )
    for raw in text.split("\n"):
        stripped = raw.strip()
        kind = ""
        if is_heading(stripped) or numbered and _BARE_NUMBER.fullmatch(stripped):
            kind = "heading"
        elif _DIVIDER.fullmatch(stripped):
            kind = "silence"
        yield Block(raw, kind)


def split_long(sentence: str, limit: int = MAX_SEGMENT) -> Iterable[str]:
    if limit < 1:
        raise ValueError("Choose a positive character limit.")
    sentence = sentence.strip()
    start = 0
    while len(sentence) - start > limit:
        window = sentence[start : start + limit]
        # Prefer a clause, then a word. Even a long unbroken token must terminate.
        cut = max(window.rfind(token) + 1 for token in (", ", "; ", ": ", "—"))
        if cut < max(1, limit // 2):
            cut = window.rfind(" ") + 1 or len(window)
        if chunk := window[:cut].strip():
            yield chunk
        start += cut
    if chunk := sentence[start:].strip():
        yield chunk


def _sentences(text: str, *, group=False) -> Iterable[str]:
    """When reading prose, keep adjacent sentences in the same bounded take."""
    start = 0
    previous = 0
    for match in _END.finditer(text):
        stop = match.end()
        if match.group() == "." and _ABBREV.search(text[max(start, stop - 12) : stop]):
            continue
        if group:
            if stop - start > MAX_SEGMENT and previous > start:
                yield from split_long(text[start:previous])
                start = previous
                while start < stop and text[start].isspace():
                    start += 1
            previous = stop
            if stop - start <= MAX_SEGMENT:
                continue
        yield from split_long(text[start:stop])
        start = stop
        while start < len(text) and text[start].isspace():
            start += 1
    if group and len(text) - start > MAX_SEGMENT and previous > start:
        yield from split_long(text[start:previous])
        start = previous
    yield from split_long(text[start:])


def _parts(text: str) -> Iterable[tuple[str, bool, bool]]:
    """Return exact narration and outer quotation spans, plus a missing-close flag."""
    start, close = 0, ""
    for mark in _MARKS.finditer(text):
        pos, char = mark.start(), mark.group()
        before, after = text[max(0, pos - 1) : pos], text[pos + 1 : pos + 2]
        if char in ("'", "’", "‘") and before.isalnum() and after.isalnum():
            continue  # apostrophe within a word
        if _ELISION.match(text, pos):
            # In "'Twas dawn. 'Go!'" the first mark is an apostrophe.
            # Keep a balanced quote such as "'Round the corner,' she said."
            boundary = _SINGLE_BOUNDARY.search(text, pos + 1, pos + MAX_SEGMENT)
            if close or not boundary or text[boundary.start() - 1].isspace():
                continue
        if close:
            if char == close:
                yield text[start : pos + 1], True, False
                start, close = pos + 1, ""
        elif char in _OPEN and (not before.isalnum() or char in "「『“«„"):
            if char in ("'", "‘") and (not after or after.isspace()):
                continue
            if text[start:pos].strip():
                yield text[start:pos], False, False
            start, close = pos, _OPEN[char]
    if text[start:].strip():
        yield text[start:], bool(close), bool(close)


def _attribution(before: str, after: str, first_person: bool) -> tuple[str, str]:
    """Use nearby reporting clauses only. Never name a pronoun or an article."""
    for clause, following in ((after[:100], True), (before[-100:], False)):
        clause = clause.strip()
        if not clause:
            continue
        for pattern in (_SUBJECT, _PRONOUN, _UNNAMED, _INVERSION):
            for match in pattern.finditer(clause):
                verb = match["verb"].casefold()
                gap = clause[: match.start()] if following else clause[match.end() :]
                if not following and (listener := _RECIPIENT.match(gap)):
                    if listener["to"] or (
                        pattern != _INVERSION
                        and verb in {"told", "asked", "warned", "ordered", "begged"}
                    ):
                        gap = gap[listener.end() :]
                if not _GAP.fullmatch(gap):
                    continue
                if pattern == _UNNAMED and "." in gap:
                    continue
                if pattern in (_PRONOUN, _UNNAMED):
                    return "", verb
                if pattern == _INVERSION:
                    # In "the guard asked Alice" the name is the listener.
                    # A standalone "asked Alice" can be a genuine inversion.
                    if verb == "told" or (
                        not following and not _GAP.fullmatch(clause[: match.start()])
                    ):
                        continue
                name = match["name"].strip()
                if name == "I" and first_person:
                    return "Narrator", verb
                if name.split()[0].casefold() in _NOT_NAME or name.casefold().endswith(("'s", "’s")):
                    return "", verb
                return name, verb
    return "", ""


def _direction(text: str, verb: str) -> tuple[str, str]:
    if verb in _QUIET:
        return "tense" if verb == "hissed" else "neutral", "whisper"
    if verb in _LOUD:
        return "urgent", "loud"
    if verb in ("laughed", "chuckled"):
        return "happy", "bright"
    if verb in _THOUGHT:
        return "thoughtful", "soft"
    if "!" in text or "！" in text:
        return "excited", "natural"
    if "?" in text or "？" in text:
        return "curious", "natural"
    return "neutral", "natural"


_ISSUES = {
    "poetry": "Check the rhythm and line breaks",
    "letter": "Choose who reads the letter",
    "table": "Check the reading order of the table",
    "footnote": "Check where the note should be read",
    "thought": "Check who is thinking",
}


class _Scene:
    def __init__(self, profile: str, number: int, paragraphs: bool = False):
        self.profile = profile
        self.number = number
        self.paragraphs = paragraphs
        self.recent: list[str] = []
        self.open_quote = ""
        self.continuation: list[dict] = []
        self.prior = ""

    def _segment(self, text, kind, speaker, verb, issue, confidence, pause):
        emotion, delivery = _direction(text, verb)
        review = issue or _ISSUES.get(kind, "")
        if self.profile == "experimental":
            review = review or "Check the reading order"
        if kind != "silence" and not any(c.isalnum() for c in text):
            kind = "silence"
            review = review or "Check the pause for this symbol"
        return {
            "text": text,
            "kind": kind,
            "scene": self.number,
            "speaker": speaker,
            "emotion": emotion,
            "delivery": delivery,
            "pause": pause,
            "confidence": min(confidence, 0.65) if review else confidence,
            "review": review,
        }

    def _voice(self, name: str) -> tuple[str, float, str]:
        if name:
            self.recent = [n for n in self.recent if n != name][-2:] + [name]
            return name, 0.96, ""
        if self.profile == "firstperson":
            # Only explicit first-person cues are claimed in _quotes.
            return "Unknown", 0.25, "Check the speaker in this exchange"
        if len(self.recent) == 2 and self.profile != "detective":
            self.recent.reverse()
            return self.recent[-1], 0.52, "Check the speaker in this exchange"
        return "Unknown", 0.25, "Identify the speaker"

    def _quotes(self, text: str, issue: str) -> Iterable[dict]:
        # Read one span either side of the current one, even for a book with
        # no paragraph breaks. tee only buffers the two-item lookahead.
        left, center, right = tee(_parts(text), 3)
        empty = ("", False, False)
        next(right, None)
        parts = zip(chain([empty], left), center, chain(right, [empty]), strict=False)
        last_speaker = ""
        for index, (previous, (phrase, quoted, unclosed), following) in enumerate(parts):
            if not quoted:
                yield from self._read(phrase, "narration", issue)
                continue
            before = previous[0] if not previous[1] else ""
            after = following[0] if not following[1] else ""
            line_issue = issue
            # In 'Alice said, "Go!" Bob replied, "No."' the second tag
            # introduces the next quote. A comma inside the quote instead
            # indicates interrupted speech, as in '"Go," Bob said, "now."'
            lead_in = (
                len(phrase) > 1
                and phrase[-2] in ".!?…"
                and len(after) <= 100
                and after.rstrip().endswith((",", ":"))
                and any(pattern.match(after.lstrip()) for pattern in (_SUBJECT, _PRONOUN, _UNNAMED))
            )
            name, verb = _attribution(
                before or (self.prior if not index else ""),
                "" if lead_in else after,
                self.profile == "firstperson",
            )
            # The second half of "Wait," he whispered. "Listen." usually continues
            # the same speech. Do not alternate twice simply because a tag intervened.
            if (
                not name
                and last_speaker
                and verb
                and _PRONOUN.search(before[-100:])
                and not _PRONOUN.search(after[:100])
            ):
                name = last_speaker
                line_issue = issue or "Check continued speech"
            continuing = not index and self.open_quote == phrase[0]
            if continuing and not name and self.continuation:
                prior_name = self.continuation[-1]["speaker"]
                if prior_name != "Unknown":
                    name = prior_name
            speaker, confidence, reason = self._voice(name)
            last_speaker = speaker if speaker != "Unknown" and not lead_in else ""
            if continuing and name:
                for line in self.continuation:
                    if line["speaker"] == "Unknown":
                        line.update(speaker=name, confidence=0.65, review="Check continued speech")
            if name or not continuing or not unclosed:
                self.continuation.clear()
            self.open_quote = phrase[0] if unclosed else ""
            if unclosed:
                reason = reason or "Check the end of this quotation"
            if _INNER.search(phrase[1:1001].removesuffix(_OPEN[phrase[0]])):
                reason = reason or "Check the quotation inside this speech"
            kind = "thought" if verb in _THOUGHT else "dialogue"
            for piece in _sentences(phrase):
                part = self._segment(piece, kind, speaker, verb, reason or line_issue, confidence, 170)
                if unclosed:
                    self.continuation.append(part)
                yield part

    def _read(self, text: str, kind: str, issue: str, name: str = "Narrator") -> Iterable[dict]:
        if kind in ("heading", "poetry"):
            chunks = split_long(text)
        else:
            chunks = _sentences(text, group=self.paragraphs and kind == "narration" and not issue)
        for piece in chunks:
            yield self._segment(piece, kind, name, "", issue, 0.99, 240)

    def read(self, block: Block) -> Iterable[dict]:
        text = " ".join(block.text.split()) if "\n" in block.text else block.text.strip()
        issue, kind = block.issue, block.kind
        if not text.startswith(self.open_quote) or not self.open_quote:
            self.open_quote = ""
            self.continuation.clear()
        if not kind and self.profile == "poetry":
            kind = "poetry"
        if not kind and self.profile == "letters":
            kind = "letter"
        if not kind and text.startswith(("—", "– ")):
            yield from self._read(text, "dialogue", "Identify the speaker", "Unknown")
        elif not kind and (cue := _cue(text, self.profile == "drama")):
            # The label is printed text. Keep it apart from the performance.
            name, start = cue
            yield from self._read(text[:start], "narration", "Check whether to read the cue")
            yield from self._read(text[start:], "dialogue", issue, name)
        elif kind:
            yield from self._read(text, kind, issue)
        elif self.profile == "nonfiction":
            yield from self._read(text, "narration", issue)
        else:
            if self.profile in ("fantasy", "scifi") and text.startswith(("<", "⟨", "[", "~")):
                issue = issue or "Check the voice for this passage"
            if self.profile == "fantasy" and re.search(
                r"\b(?:sang|chanted|recited)\b", text, re.IGNORECASE
            ):
                issue = issue or "Check for verse or a song"
            if self.profile == "drama":
                issue = issue or "Check the cue or stage direction"
            yield from self._quotes(text, issue)
        self.prior = text[-100:] if text.endswith((",", ":")) else ""


def make_book(
    blocks: Iterable[Block],
    *,
    title="",
    author="",
    profile="fiction",
    cover=None,
    warnings=None,
    paragraphs=False,
) -> dict:
    chapters = []
    source, segments = [], []
    body_started = False
    chapter_title = ""
    scene = _Scene(profile, 1, paragraphs)
    total = count = 0

    def finish():
        if segments:
            segments[-1]["pause"] = max(segments[-1]["pause"], 900)
            chapters.append(
                {
                    "title": chapter_title or "Opening",
                    "source": "\n".join(source),
                    "segments": segments,
                }
            )

    for block in blocks:
        text = block.text.strip()
        total += len(block.text) + 1
        if total > MAX_TEXT:
            raise ValueError("This book is too long. Please import one volume at a time.")
        if block.chapter or block.kind == "heading":
            if segments and (block.chapter or body_started):
                finish()
                source, segments = [], []
                scene = _Scene(profile, 1, paragraphs)
                body_started = False
            if segments and is_heading(chapter_title) and not is_heading(text):
                chapter_title = f"{chapter_title} — {text}"[:200]
            else:
                chapter_title = (block.chapter or text)[:200]
        source.append(block.text)
        if not text and block.kind != "silence":
            if segments:
                segments[-1]["pause"] = max(segments[-1]["pause"], 580)
            continue
        if block.kind != "heading":
            body_started = True
        divider = block.kind == "silence" or _DIVIDER.fullmatch(text)
        if divider:
            parts = (
                scene._segment(piece, "silence", "Narrator", "", "", 1.0, 1000)
                for piece in (split_long(text) if text else ("",))
            )
        else:
            parts = scene.read(block)
        for segment in parts:
            count += 1
            if count > MAX_SEGMENTS:
                raise ValueError("Too many script lines. Please import one volume at a time.")
            segments.append(segment)
        if divider:
            scene = _Scene(profile, scene.number + 1, paragraphs)
        pause = 850 if block.kind == "heading" else 380
        segments[-1]["pause"] = max(segments[-1]["pause"], pause)
    finish()
    if not chapters:
        raise ValueError("No readable text found. Try another format or paste text from the book.")
    if len(chapters) == 1 and not chapter_title:
        chapters[0]["title"] = title or "Chapter 1"
    first = chapters[0]["title"]
    return {
        "title": title or (first if first not in ("Opening", "Chapter 1") else "Untitled book"),
        "author": author,
        "cover": cover,
        "warnings": list(warnings or []),
        "chapters": chapters,
    }

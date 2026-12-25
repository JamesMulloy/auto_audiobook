"""Offline dialogue regressions. Preserve printed cues and all punctuation."""

from pathlib import Path

import pytest

from studio.importer import parse_text


def _dialogue(source, profile="fiction"):
    (chapter,) = parse_text(source, profile=profile)["chapters"]
    assert chapter["source"] == source
    segments = chapter["segments"]
    assert "".join(source.split()) == "".join("".join(s["text"].split()) for s in segments)
    return [s for s in segments if s["kind"] == "dialogue"]


@pytest.mark.parametrize(
    "source, speaker",
    [
        ("Alice told Bob, “Stay.”", "Alice"),
        ("Then Alice asked Ben, “Why?”", "Alice"),
        ("Dr. O’Neil whispered to Mary Jane: “Listen.”", "Dr. O’Neil"),
        ("“Come here,” she told Ben.", "Unknown"),
        ("She asked Ben, “Why?”", "Unknown"),
        ("The guard asked Ben, “Why?”", "Unknown"),
        ("“No,” everyone shouted.", "Unknown"),
        ("“Run!” said Janet’s brother.", "Unknown"),
        ("“Hurry!”—cried Anne-Marie.", "Anne-Marie"),
        ("'Twas almost dawn. 'Run!' yelled Tom.", "Tom"),
        ("'Round the corner,' said Sam.", "Sam"),
    ],
)
def test_nearby_reporting_clause(source, speaker):
    (line,) = _dialogue(source)
    assert line["speaker"] == speaker
    assert bool(line["review"]) == (speaker == "Unknown")


def test_first_person_reporting_with_recipient():
    (line,) = _dialogue("I quietly told June, “Wait.”", "firstperson")
    assert line["speaker"] == "Narrator"


def test_separate_leading_tags_in_one_paragraph():
    lines = _dialogue("Alice whispered, “Go!” Bob replied, “No.”")
    assert [(s["speaker"], s["delivery"]) for s in lines] == [("Alice", "whisper"), ("Bob", "natural")]


def test_pronoun_lead_in_does_not_replace_or_repeat_the_previous_speaker():
    first, second = _dialogue('Alice whispered, "Go!" he answered, "No."')
    assert (first["speaker"], first["delivery"]) == ("Alice", "whisper")
    assert (second["speaker"], second["delivery"]) == ("Unknown", "natural")
    assert second["review"]


@pytest.mark.parametrize("subject", ["the guard", "everyone"])
def test_unnamed_speaker_keeps_delivery(subject):
    (line,) = _dialogue(f'"Hurry!" {subject} shouted.')
    assert (line["speaker"], line["delivery"], line["emotion"]) == ("Unknown", "loud", "urgent")
    assert line["review"]


def test_unrelated_shout_does_not_change_delivery():
    (line,) = _dialogue('Alice whispered, "Hurry!" The door opened and everyone shouted.')
    assert (line["speaker"], line["delivery"]) == ("Alice", "whisper")


def test_unnamed_tag_does_not_carry_over_to_the_next_sentence():
    first, second = _dialogue('"Hurry!" the guard shouted. "What?"')
    assert [first["delivery"], second["delivery"]] == ["loud", "natural"]
    assert first["review"] and second["review"]


def test_pronoun_in_interrupted_dialogue_still_applies_to_both_halves():
    lines = _dialogue('"Wait," she whispered, "listen."')
    assert [s["delivery"] for s in lines] == ["whisper", "whisper"]
    assert all(s["speaker"] == "Unknown" and s["review"] for s in lines)


def test_interrupted_speech_with_recipient_and_apostrophes():
    lines = _dialogue("‘Don’t tell ’em,’ whispered Mae to Tom, ‘we’re here.’")
    assert [s["text"] for s in lines] == ["‘Don’t tell ’em,’", "‘we’re here.’"]
    assert all(s["speaker"] == "Mae" and s["delivery"] == "whisper" for s in lines)


def test_unrelated_action_does_not_continue_a_speaker():
    lines = _dialogue("“Go,” Nell whispered. The wind rose. “Who’s there?”")
    assert [s["speaker"] for s in lines] == ["Nell", "Unknown"]
    assert lines[1]["review"] and lines[1]["delivery"] == "natural"


@pytest.mark.parametrize(
    "cue, speaker",
    [
        ("MARA (quietly):", "Mara"),
        ("Dr. Lee [aside]:", "Dr. Lee"),
        ("FIRST GUARD. (to Mara)", "First Guard"),
        ("MARA: [whispering]", "Mara"),
        ("DR. LEE:", "Dr. Lee"),
        ("J. SMITH:", "J. Smith"),
        ("J. R. SMITH:", "J. R. Smith"),
        ("J. Smith (aside):", "J. Smith"),
        ("STAGE MANAGER:", "Stage Manager"),
    ],
)
def test_script_directions_are_preserved_outside_dialogue(cue, speaker):
    lines = _dialogue(f"{cue} Listen. Can you hear it?", "drama")
    assert [(s["speaker"], s["text"]) for s in lines] == [
        (speaker, "Listen."),
        (speaker, "Can you hear it?"),
    ]


@pytest.mark.parametrize(
    "source",
    ["SCENE II: A cell.", "[Lights: fade.]", "She said: Wait.", "NOTE: Rain.", "I. INTRO. Rain."],
)
def test_stage_notes_do_not_become_cast_members(source):
    assert not _dialogue(source, "drama")


def test_sample_chapter_lengths():
    source = (Path(__file__).parents[1] / "studio" / "sample.txt").read_text(encoding="utf-8")
    assert [len(c["segments"]) for c in parse_text(source)["chapters"]] == [12, 11]

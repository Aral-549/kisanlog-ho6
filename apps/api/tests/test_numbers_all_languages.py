"""Spoken/written quantities, land units and durations in all 10 languages (+ Hinglish/English)."""

from datetime import date

import pytest

from app.normalize import extract_area, extract_duration, extract_sowing_date, normalize_transcript

AREAS = [
    ("do acre", 2, "acre"), ("paanch bigha", 5, "bigha"), ("teen guntha", 3, "guntha"),
    ("2 katha", 2, "katha"), ("dhai acre", 2.5, "acre"), ("ek hectare", 1, "hectare"),
    ("साढ़े तीन एकड़", 3.5, "acre"), ("पाँच बीघा", 5, "bigha"),
    ("১০ একর", 10, "acre"), ("৫ কাঠা", 5, "katha"),
    ("दोन एकर", 2, "acre"), ("तीन गुंठे", 3, "guntha"),
    ("இரண்டு ஏக்கர்", 2, "acre"), ("3 ஏக்கரில்", 3, "acre"),
    ("రెండు ఎకరాలు", 2, "acre"), ("అయిదు ఎకరాలు", 5, "acre"),
    ("ಎರಡು ಎಕರೆ", 2, "acre"), ("ಮೂರು ಗುಂಟೆ", 3, "guntha"),
    ("બે એકર", 2, "acre"), ("પાંચ વીઘા", 5, "bigha"),
    ("രണ്ട് ഏക്കർ", 2, "acre"), ("മൂന്ന് സെന്റ്", 3, "decimal"),
    ("ਦੋ ਏਕੜ", 2, "acre"), ("ਢਾਈ ਏਕੜ", 2.5, "acre"),
    ("ଦୁଇ ଏକର", 2, "acre"), ("୫ ଡିସମିଲ", 5, "decimal"),
]

DURATIONS = [
    ("teen hafte se", 3, "week"), ("2 days", 2, "day"), ("ek mahine se", 1, "month"),
    ("দুই সপ্তাহ ধরে", 2, "week"), ("तीन आठवड्यांपासून", 3, "week"),
    ("மூன்று வாரங்களாக", 3, "week"), ("మూడు వారాల నుండి", 3, "week"),
    ("ಮೂರು ವಾರದಿಂದ", 3, "week"), ("ત્રણ અઠવાડિયાથી", 3, "week"),
    ("മൂന്ന് ആഴ്ചയായി", 3, "week"), ("ਤਿੰਨ ਹਫ਼ਤਿਆਂ ਤੋਂ", 3, "week"),
    ("ତିନି ସପ୍ତାହ ଧରି", 3, "week"),
    ("পাঁচ দিন", 5, "day"), ("நான்கு நாட்களாக", 4, "day"), ("రెండు రోజులుగా", 2, "day"),
]


@pytest.mark.parametrize("text,amount,unit", AREAS)
def test_area_in_every_language(text: str, amount: float, unit: str) -> None:
    area, _ = extract_area(normalize_transcript(text))
    assert area is not None, text
    assert (area.amount, area.unit) == (amount, unit), text


@pytest.mark.parametrize("text,amount,unit", DURATIONS)
def test_duration_in_every_language(text: str, amount: float, unit: str) -> None:
    dur, _ = extract_duration(normalize_transcript(text))
    assert dur is not None, text
    assert (dur.amount, dur.unit) == (amount, unit), text


SOWING = [
    ("Diwali ke baad boya tha", "2026-11-08"),
    ("दीवाली के बाद बोया", "2026-11-08"),
    ("தீபாவளிக்கு பிறகு விதைத்தேன்", "2026-11-08"),
    ("Holi ke baad bowai ki", "2026-03-04"),
    ("pichhle mahine boya", "2026-11-13"),
    ("sowed last month", "2026-11-13"),
    ("pandrah November ko boya", "2026-11-15"),
]


@pytest.mark.parametrize("text,iso", SOWING)
def test_sowing_date_anchors(text: str, iso: str) -> None:
    val, _ = extract_sowing_date(normalize_transcript(text), today=date(2026, 12, 13))
    assert val is not None and val.iso == iso, text


def test_festival_in_a_duration_sentence_is_not_a_sowing_date() -> None:
    val, _ = extract_sowing_date(normalize_transcript("Diwali ke baad se patte peele hain"), today=date(2026, 12, 13))
    assert val is None

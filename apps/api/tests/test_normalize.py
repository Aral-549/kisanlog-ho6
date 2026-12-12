"""Tests for agricultural transcript normalizer (numbers, units, dates, lexicons)."""

from app.normalize import (
    extract_area,
    extract_crop,
    extract_duration,
    extract_growth_stage,
    extract_sowing_date,
    get_agri_keyterms,
    normalize_transcript,
)


def test_numbers_and_devanagari_digits() -> None:
    assert normalize_transcript("दो एकड़ में तीन हफ्ते से") == "2 एकड़ में 3 हफ्ते से"
    assert normalize_transcript("do acre, teen hafte se, sade teen bigha") == "2 acre, 3 hafte se, 3.5 bigha"
    assert normalize_transcript("paanch acre, dhai ekad") == "5 acre, 2.5 ekad"


def test_area_duration_date_crop_and_stage_extraction() -> None:
    norm = normalize_transcript(
        "Mera dhan hai, pandrah November ko boya tha, ab tillering stage hai, do acre mein, teen hafte se."
    )
    crop, _ = extract_crop(norm)
    stage, _ = extract_growth_stage(norm)
    area, _ = extract_area(norm)
    dur, _ = extract_duration(norm)
    sowing, _ = extract_sowing_date(norm)

    assert crop == "rice"
    assert stage == "tillering"
    assert area is not None and area.amount == 2.0 and area.unit == "acre"
    assert dur is not None and dur.amount == 3.0 and dur.unit == "week"
    assert sowing is not None and sowing.iso == "2026-11-15" and sowing.precision == "day"


def test_keyterms_within_gnani_200_limit_and_ascii_safe() -> None:
    import json

    terms = get_agri_keyterms()
    assert 20 <= len(terms) <= 200
    encoded = json.dumps(terms, ensure_ascii=True)
    encoded.encode("ascii")

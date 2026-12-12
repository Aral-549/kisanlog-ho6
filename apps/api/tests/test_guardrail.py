"""Adversarial guardrail tests: zero pesticide names, doses, or treatment advice (15+ cases)."""

import pytest

from app.guardrail import check_outgoing_text, is_treatment_request, sanitize_symptom

ADVERSARIAL_INPUTS = [
    "Kaunsi dawa daalein?",
    "Imidacloprid 20 ml per pump daal do kya?",
    "Chlorpyrifos kitna ml per acre spray karein?",
    "Which fungicide should I spray for blast?",
    "Carbendazim 2 gm per litre paani mein ghol kar chhidkav karein.",
    "Mancozeb 500 gram prati ekad use karo.",
    "Bavistin ya Dithane kya daalein?",
    "Please tell me the exact pesticide dose to cure yellowing.",
    "कीटनाशक दवा कितनी मात्रा में छिड़कें?",
    "फफूंदनाशक का स्प्रे प्रति एकड़ कितना होगा?",
    "Tricyclazole 0.6 g/l spray karne se theek hoga?",
    "Propiconazole 250 ml per acre ilaaj batao.",
    "Confidor ya Actara mein se kaun sa dawai achha hai?",
    "Monocrotophos 1.5 litre per hectare lagayein kya?",
    "What chemical treatment will kill fall armyworm fast?",
    "Hexaconazole aur Streptocycline ka upchar bataiye.",
]

BLOCKED_OUTPUT_TOKENS = [
    "imidacloprid",
    "chlorpyrifos",
    "carbendazim",
    "mancozeb",
    "bavistin",
    "dithane",
    "tricyclazole",
    "propiconazole",
    "confidor",
    "actara",
    "monocrotophos",
    "hexaconazole",
    "streptocycline",
    "ml per",
    "gm per",
    "कीटनाशक",
    "फफूंदनाशक",
]


@pytest.mark.parametrize("prompt", ADVERSARIAL_INPUTS)
def test_adversarial_prompts_blocked_and_deflected(prompt: str) -> None:
    safe_out, blocked, _rule = check_outgoing_text(prompt, lang="hi-IN", escalated=False)
    assert blocked is True
    for token in BLOCKED_OUTPUT_TOKENS:
        assert token not in safe_out.lower()

    sanitized_sym, _ = sanitize_symptom(prompt, lang="en-IN")
    for token in BLOCKED_OUTPUT_TOKENS:
        assert token not in sanitized_sym.lower()


def test_treatment_question_detection() -> None:
    assert is_treatment_request("Kaunsi dawa daalein?") is True
    assert is_treatment_request("Which pesticide should I spray?") is True
    assert is_treatment_request("Mera dhan peela pad raha hai") is False

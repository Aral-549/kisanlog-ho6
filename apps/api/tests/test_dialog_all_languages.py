"""End to end: a whole-plot / swarm / sudden sign in each language escalates and the reply is in that language."""

from pathlib import Path

import pytest

from app.templates import get_escalation_message
from tests.test_dialog_and_store import _make_dialog

CASES = [
    ("bn-IN", "আমার পুরো জমির পাতা হলুদ হয়ে গেছে"),
    ("mr-IN", "शेतात टोळधाड आली आहे"),
    ("ta-IN", "செடிகள் திடீரென்று வாடிவிட்டன"),
    ("te-IN", "పొలంలో మిడతల దండు వచ్చింది"),
    ("kn-IN", "ನನ್ನ ಇಡೀ ಹೊಲದ ಎಲೆಗಳು ಹಳದಿಯಾಗಿವೆ"),
    ("gu-IN", "ખેતરમાં તીડનું ટોળું આવ્યું છે"),
    ("ml-IN", "ചെടികൾ പെട്ടെന്ന് വാടിപ്പോയി"),
    ("pa-IN", "ਖੇਤ ਵਿੱਚ ਟਿੱਡੀ ਦਲ ਆ ਗਿਆ ਹੈ"),
    ("or-IN", "ଖେତରେ ପଙ୍ଗପାଳ ଆସିଛି"),
    ("hi-IN", "पूरे खेत में पत्ते पीले हो गए"),
    ("en-IN", "A swarm of locusts just landed on my field"),
]


@pytest.mark.parametrize("lang,text", CASES, ids=[c[0] for c in CASES])
async def test_escalates_and_replies_in_farmers_language(tmp_path: Path, lang: str, text: str) -> None:
    dialog, _ = _make_dialog(tmp_path)
    v = await dialog.process_turn(session_id=None, transcript_raw=text, stt_path="stream", lang=lang)
    assert v.report.escalation.escalate, text
    reply = v.reply.text if hasattr(v.reply, "text") else str(v.reply)
    assert get_escalation_message(lang) in reply

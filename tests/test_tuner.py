import re

from app.main import STATIC_DIR

LOWEST_RECORDED = 40  # E2: the lowest file in samples/steel
MAX_SHIFT = 3  # semitones audio.js may slow a higher recording down for a lower note
HIGHEST_RECORDED = 79


def _tunings() -> dict[str, list[int]]:
    source = (STATIC_DIR / "js" / "tunings.js").read_text(encoding="utf-8")
    found = re.findall(r"id: '([\w-]+)',[^\n]*?midi: \[([\d, ]+)\]", source)
    return {name: [int(n) for n in notes.split(",")] for name, notes in found}


def test_tunings_are_six_ascending_strings_the_player_can_hear() -> None:
    tunings = _tunings()
    assert len(tunings) == 6
    for name, notes in tunings.items():
        assert len(notes) == 6, name
        assert notes == sorted(notes), name
        # a note is either recorded or within reach of a recording one to three semitones higher
        assert min(notes) >= LOWEST_RECORDED - MAX_SHIFT, name
        assert max(notes) <= HIGHEST_RECORDED, name


def test_standard_tuning_is_e_a_d_g_b_e() -> None:
    assert _tunings()["standard"] == [40, 45, 50, 55, 59, 64]


def test_the_tuner_is_listed_for_offline_use() -> None:
    sw = (STATIC_DIR / "sw.js").read_text(encoding="utf-8")
    assert "'/js/tunings.js'" in sw
    assert "'/js/views/tuner.js'" in sw

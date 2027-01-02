SHARPS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
FLATS = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
NOTE_INDEX = {
    **{name: i for i, name in enumerate(SHARPS)},
    **{name: i for i, name in enumerate(FLATS)},
    # Rare spellings that do occur in sheets, and H: the German and Russian name of B.
    **{"E#": 5, "B#": 0, "Cb": 11, "Fb": 4, "H": 11},
}

SHARPS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
FLATS = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
NOTE_INDEX = {
    **{name: i for i, name in enumerate(SHARPS)},
    **{name: i for i, name in enumerate(FLATS)},
}

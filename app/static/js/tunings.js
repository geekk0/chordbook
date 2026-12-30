// Guitar tunings, lowest string (6th) first, as MIDI numbers: E2 = 40. Every note is within reach
// of the recordings in samples/steel (E2-G5) or a few semitones below them (see audio.js).
export const TUNINGS = [
  { id: 'standard', name: 'Standard', midi: [40, 45, 50, 55, 59, 64] },
  { id: 'drop-d', name: 'Drop D', midi: [38, 45, 50, 55, 59, 64] },
  { id: 'half-down', name: 'Half step down', midi: [39, 44, 49, 54, 58, 63], flats: true },
  { id: 'full-down', name: 'Full step down', midi: [38, 43, 48, 53, 57, 62] },
  { id: 'dadgad', name: 'DADGAD', midi: [38, 45, 50, 55, 57, 62] },
  { id: 'open-g', name: 'Open G', midi: [38, 43, 50, 55, 59, 62] },
];

const SHARPS = ['C', 'C♯', 'D', 'D♯', 'E', 'F', 'F♯', 'G', 'G♯', 'A', 'A♯', 'B'];
const FLATS = ['C', 'D♭', 'D', 'E♭', 'E', 'F', 'G♭', 'G', 'A♭', 'A', 'B♭', 'B'];

// 40 -> { name: 'E', octave: 2 }. The flat tunings are written with flats (E♭, not D♯).
export function noteName(midi, flats = false) {
  return { name: (flats ? FLATS : SHARPS)[midi % 12], octave: Math.floor(midi / 12) - 1 };
}

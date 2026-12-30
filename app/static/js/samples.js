// Recorded acoustic guitar notes (see samples/steel/LICENSE.txt), one mp3 per semitone. They are
// optional: when the manifest or a note is missing, audio.js falls back to the synthesised string.

const BASE = '/samples/steel/';

let manifest = null;
const decoded = new Map();

function loadManifest() {
  if (!manifest) {
    manifest = fetch(`${BASE}manifest.json`)
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null);
  }
  return manifest;
}

// Every note used by the app, as plain requests: the service worker keeps them for offline use.
export async function preloadSamples() {
  const list = await loadManifest();
  if (!list) return 0;
  const files = Object.values(list.notes);
  await Promise.all(files.map((file) => fetch(BASE + file).catch(() => null)));
  return files.length;
}

// Even out the recordings: they were not all captured at the same level.
function normalize(buffer, level = 0.9) {
  let peak = 0;
  for (let c = 0; c < buffer.numberOfChannels; c++) {
    for (const value of buffer.getChannelData(c)) peak = Math.max(peak, Math.abs(value));
  }
  if (peak === 0) return buffer;
  for (let c = 0; c < buffer.numberOfChannels; c++) {
    const data = buffer.getChannelData(c);
    for (let i = 0; i < data.length; i++) data[i] = (data[i] / peak) * level;
  }
  return buffer;
}

// The decoded note as an AudioBuffer, or null when there is no recording of it.
export async function sampleBuffer(ac, midi) {
  const list = await loadManifest();
  const file = list?.notes[midi];
  if (!file) return null;
  const key = `${ac.sampleRate}:${midi}`;
  if (!decoded.has(key)) {
    decoded.set(
      key,
      fetch(BASE + file)
        .then((response) => (response.ok ? response.arrayBuffer() : Promise.reject(new Error(String(response.status)))))
        .then((bytes) => ac.decodeAudioData(bytes))
        .then(normalize)
        .catch(() => null),
    );
  }
  return decoded.get(key);
}

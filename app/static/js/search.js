// Client-side fuzzy search over the whole library (hundreds of songs fit in memory).
// Higher score = better, 0..1. Handles typos, partial words, extra noise words (voice input).

export function normalize(text) {
  return text
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
}

const tokens = (text) => {
  const n = normalize(text);
  return n ? n.split(' ') : [];
};

export function editDistance(a, b) {
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) {
      row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = row;
  }
  return prev[b.length];
}

export function tokenScore(q, t) {
  if (q === t) return 1;
  if (t.startsWith(q)) return 0.9;
  if (q.length >= 3 && t.includes(q)) return 0.7;
  const allowed = q.length >= 7 ? 2 : q.length >= 4 ? 1 : 0;
  if (allowed) {
    const d = Math.min(editDistance(q, t), editDistance(q, t.slice(0, q.length)));
    if (d <= allowed) return 0.65 - 0.15 * d;
  }
  return 0;
}

const MIN_SCORE = 0.35;
const ARTIST_WEIGHT = 0.9;

export function scoreSong(queryTokens, song) {
  const title = tokens(song.title);
  const artist = tokens(song.artist ?? '');
  let sum = 0;
  for (const q of queryTokens) {
    let best = 0;
    for (const t of title) best = Math.max(best, tokenScore(q, t));
    for (const t of artist) best = Math.max(best, ARTIST_WEIGHT * tokenScore(q, t));
    sum += best;
  }
  let score = sum / queryTokens.length;
  if (normalize(song.title).startsWith(queryTokens.join(' '))) score = Math.min(1, score + 0.1);
  return score;
}

export function search(songs, query) {
  const queryTokens = tokens(query);
  if (!queryTokens.length) return songs.map((song) => ({ song, score: 0 }));
  return songs
    .map((song) => ({ song, score: scoreSong(queryTokens, song) }))
    .filter((r) => r.score >= MIN_SCORE)
    .sort((a, b) => b.score - a.score || a.song.title.localeCompare(b.song.title));
}

// Open the song straight away only when the top hit is clearly the one: either a strong match
// with a clear lead, or a weaker one (voice input with filler words like "play ... by ...")
// that is at least twice as good as the runner-up.
export function isConfident(results) {
  if (!results.length) return false;
  const [top, second] = results;
  if (!second) return top.score >= 0.4;
  if (top.score >= 0.8) return top.score - second.score >= 0.15;
  return top.score >= 0.4 && top.score >= 2 * second.score;
}

// Voice search can open a song before the speaker has finished. The partial phrases are noisy,
// so that takes a clear leader (the same rule as for a final phrase, with a high score) that is
// the same song in `required` partial results in a row.
const EARLY_MIN_SCORE = 0.8;

export function createEarlyPicker(songs, { required = 2 } = {}) {
  let lastId = null;
  let streak = 0;
  return (partial) => {
    const results = search(songs, partial);
    if (!isConfident(results) || results[0].score < EARLY_MIN_SCORE) {
      lastId = null;
      streak = 0;
      return null;
    }
    const { song } = results[0];
    streak = song.id === lastId ? streak + 1 : 1;
    lastId = song.id;
    return streak >= required ? song : null;
  };
}

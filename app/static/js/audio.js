// Chord sound. Recorded notes (samples.js) when they are available, otherwise a synthesised
// string. The synthesis is modelled on an acoustic guitar:
//   - a string: Karplus-Strong loop (highs die faster than lows, like a real string), excited by
//     soft, filtered noise shaped by the pick position instead of a raw noise burst;
//   - a body: resonances of the top plate and the air inside, which carry most of the timbre of
//     an acoustic guitar, plus a little room so it does not sound dry.
// Both work offline. Browsers only start audio from a user gesture; strum() is called from a click.

import { sampleBuffer } from './samples.js';

const NOTE_SECONDS = 2.6;
const STRUM_DELAY = 0.034; // seconds between strings: a down-strum from the low E
const STRUM_JITTER = 0.006; // a hand is never exact
const PICK_POSITION = 0.16; // where along the string it is plucked (fraction of its length)
const EXCITATION_SMOOTHING = 0.32; // one-pole coefficient: lower is softer (about 2.5 kHz)
const NOTE_GAIN = 0.26; // six strings at once must not clip (checked with an offline render)
const THUMP_GAIN = 0.09;
const SAMPLE_GAIN = 0.34; // recorded notes are normalised to the same peak
// Time for a note to die away by 60 dB: long on the low strings, shorter on the high ones.
const T60_LOW = 3.6;
const T60_HIGH = 1.6;

let context = null;
let output = null;
let sampleOutput = null;
const buffers = new Map();

export const frequency = (midi) => 440 * 2 ** ((midi - 69) / 12);

// Deterministic noise (a tiny LCG) so the same note always sounds the same.
function noise(seed) {
  let state = (seed * 2654435761) >>> 0;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 2 ** 31 - 1;
  };
}

function excitation(period, seed) {
  const line = new Float32Array(period);
  const random = noise(seed);
  for (let i = 0; i < period; i++) line[i] = random();
  // Pick position: plucking at a fraction of the string cancels the harmonics that have a node
  // there (a comb filter) - the difference between plucking near the bridge and over the hole.
  const lag = Math.max(1, Math.round(period * PICK_POSITION));
  const combed = line.map((value, i) => value - line[(i - lag + period) % period]);
  // Two passes of a one-pole low-pass take the harsh top off the initial burst.
  for (let pass = 0; pass < 2; pass++) {
    let previous = combed[period - 1];
    for (let i = 0; i < period; i++) {
      previous += EXCITATION_SMOOTHING * (combed[i] - previous);
      combed[i] = previous;
    }
  }
  const mean = combed.reduce((sum, v) => sum + v, 0) / period;
  return combed.map((v) => v - mean);
}

export function karplusStrong(midi, sampleRate, seconds = NOTE_SECONDS) {
  const freq = frequency(midi);
  // The loop delays the signal by `period` samples, minus half a sample (the averaging filter
  // looks one step ahead in the line) plus a fraction `d` from the all-pass below. Making the sum
  // exactly sampleRate / freq keeps the pitch right (rounding the period alone is 40 cents off
  // on high notes).
  const total = sampleRate / freq + 0.5;
  const period = Math.max(2, Math.floor(total - 0.5));
  const d = total - period;
  const allpass = (1 - d) / (1 + d);
  // A fixed loop gain would kill high notes (more loops per second) far too fast.
  const t60 = T60_LOW + ((T60_HIGH - T60_LOW) * Math.min(1, Math.max(0, midi - 40))) / 40;
  const gain = 10 ** (-3 / (t60 * freq));

  const line = excitation(period, midi);
  const out = new Float32Array(Math.floor(sampleRate * seconds));
  let index = 0;
  let previousInput = 0;
  let previousOutput = 0;
  let peak = 0;
  for (let n = 0; n < out.length; n++) {
    const current = line[index];
    const averaged = gain * 0.5 * (current + line[(index + 1) % period]);
    const shifted = allpass * averaged + previousInput - allpass * previousOutput;
    previousInput = averaged;
    previousOutput = shifted;
    line[index] = shifted;
    index = (index + 1) % period;
    out[n] = current;
    peak = Math.max(peak, Math.abs(current));
  }
  const fadeOut = Math.floor(sampleRate * 0.25);
  for (let n = 0; n < out.length; n++) {
    const fade = Math.min(1, (out.length - n) / fadeOut);
    out[n] = (out[n] / peak) * 0.9 * fade;
  }
  return out;
}

// A short, dark room: decaying noise, a different one per channel.
function roomImpulse(ac) {
  const length = Math.floor(ac.sampleRate * 0.9);
  const impulse = ac.createBuffer(2, length, ac.sampleRate);
  for (let channel = 0; channel < 2; channel++) {
    const data = impulse.getChannelData(channel);
    const random = noise(1000 + channel);
    let smooth = 0;
    for (let i = 0; i < length; i++) {
      smooth += 0.25 * (random() - smooth); // darken the tail
      data[i] = smooth * Math.exp((-6.5 * i) / length);
    }
  }
  return impulse;
}

// The guitar body and the room, in front of `ac.destination`. Returns the node to connect
// strings to.
export function createOutput(ac) {
  const body = [
    ['peaking', 98, 2.4, 5], // top-plate / air resonance: the "warmth" of an acoustic
    ['peaking', 205, 2.0, 3],
    ['peaking', 430, 1.6, 2],
    ['highshelf', 2800, 0.7, -7], // no fizz
    ['lowpass', 7000, 0.7, 0],
  ].map(([type, frequencyHz, q, gainDb]) => {
    const filter = ac.createBiquadFilter();
    filter.type = type;
    filter.frequency.value = frequencyHz;
    filter.Q.value = q;
    filter.gain.value = gainDb;
    return filter;
  });
  const bus = ac.createGain();
  body.reduce((from, to) => from.connect(to) && to, bus);
  // A gentle limiter: the default compressor settings pump audibly on a strum.
  const limiter = ac.createDynamicsCompressor();
  limiter.threshold.value = -14;
  limiter.knee.value = 18;
  limiter.ratio.value = 3;
  limiter.attack.value = 0.008;
  limiter.release.value = 0.3;
  const dry = ac.createGain();
  dry.gain.value = 0.9;
  const room = ac.createConvolver();
  room.buffer = roomImpulse(ac);
  const wet = ac.createGain();
  wet.gain.value = 0.16;
  body[body.length - 1].connect(limiter);
  limiter.connect(dry).connect(ac.destination);
  limiter.connect(room).connect(wet).connect(ac.destination);
  return bus;
}

function bufferFor(ac, midi) {
  const key = `${ac.sampleRate}:${midi}`;
  if (!buffers.has(key)) {
    const data = karplusStrong(midi, ac.sampleRate);
    const buffer = ac.createBuffer(1, data.length, ac.sampleRate);
    buffer.copyToChannel(data, 0);
    buffers.set(key, buffer);
  }
  return buffers.get(key);
}

// Low strings carry more weight on a guitar; the highest ones are thin.
const tilt = (midi) => 1 - 0.35 * Math.min(1, Math.max(0, (midi - 40) / 40));

// The knock of the top plate when the strings are struck: a short, decaying low rumble. A
// plucked string alone has no attack at all; this is a large part of what makes it "wooden".
function thumpBuffer(ac) {
  const key = `${ac.sampleRate}:thump`;
  if (!buffers.has(key)) {
    const length = Math.floor(ac.sampleRate * 0.12);
    const buffer = ac.createBuffer(1, length, ac.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < length; i++) {
      const t = i / ac.sampleRate;
      const envelope = Math.exp(-t * 38);
      data[i] = envelope * (Math.sin(2 * Math.PI * 104 * t) + 0.6 * Math.sin(2 * Math.PI * 187 * t));
    }
    buffers.set(key, buffer);
  }
  return buffers.get(key);
}

// Plays `notes` (MIDI numbers, lowest string first) on `ac` into `destination`, starting at `when`.
export function scheduleStrum(ac, destination, notes, when, random = Math.random) {
  const thump = ac.createBufferSource();
  thump.buffer = thumpBuffer(ac);
  const thumpGain = ac.createGain();
  thumpGain.gain.value = THUMP_GAIN;
  thump.connect(thumpGain).connect(destination);
  thump.start(when);
  notes.forEach((midi, i) => {
    const source = ac.createBufferSource();
    source.buffer = bufferFor(ac, midi);
    const gain = ac.createGain();
    gain.gain.value = NOTE_GAIN * tilt(midi) * (1 - 0.05 * i) * (0.92 + 0.16 * random());
    source.connect(gain).connect(destination);
    const jitter = (random() - 0.5) * 2 * STRUM_JITTER;
    source.start(Math.max(when, when + i * STRUM_DELAY + jitter));
  });
}

// Recordings already contain the body and the room: only a limiter in front of the speakers.
function createSampleOutput(ac) {
  const limiter = ac.createDynamicsCompressor();
  limiter.threshold.value = -12;
  limiter.knee.value = 14;
  limiter.ratio.value = 3;
  limiter.attack.value = 0.006;
  limiter.release.value = 0.3;
  limiter.connect(ac.destination);
  return limiter;
}

export function scheduleSamples(ac, destination, notes, buffers, when, random = Math.random) {
  notes.forEach((midi, i) => {
    const source = ac.createBufferSource();
    source.buffer = buffers[i];
    const gain = ac.createGain();
    gain.gain.value = SAMPLE_GAIN * tilt(midi) * (1 - 0.05 * i) * (0.92 + 0.16 * random());
    source.connect(gain).connect(destination);
    const jitter = (random() - 0.5) * 2 * STRUM_JITTER;
    source.start(Math.max(when, when + i * STRUM_DELAY + jitter));
  });
}

function ensureContext() {
  if (!context) {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) return null;
    context = new AudioContextClass();
    output = createOutput(context);
    sampleOutput = createSampleOutput(context);
  }
  if (context.state === 'suspended') context.resume();
  return context;
}

// Must be called from a user gesture (the context is created and resumed synchronously).
export async function strum(notes) {
  const ac = ensureContext();
  if (!ac || !notes.length) return false;
  const buffers = await Promise.all(notes.map((midi) => sampleBuffer(ac, midi)));
  const when = ac.currentTime + 0.01;
  if (buffers.every(Boolean)) scheduleSamples(ac, sampleOutput, notes, buffers, when);
  else scheduleStrum(ac, output, notes, when); // no recording of some note: synthesise the chord
  return true;
}

// A recording lower than the lowest one is made by slowing down a higher one: Drop D and the
// "down" tunings need D2 and E-flat2, one or two semitones under the lowest recorded string.
const MAX_SHIFT = 3;

async function recordedNote(ac, midi) {
  for (let up = 0; up <= MAX_SHIFT; up++) {
    const buffer = await sampleBuffer(ac, midi + up);
    if (buffer) return { buffer, rate: 2 ** (-up / 12) };
  }
  return null;
}

// One note, for tuning by ear. Must be called from a user gesture (or after one: repeating later
// is fine, the context is already running).
export async function pluck(midi) {
  const ac = ensureContext();
  if (!ac) return false;
  const recorded = await recordedNote(ac, midi);
  const when = ac.currentTime + 0.01;
  if (!recorded) {
    scheduleStrum(ac, output, [midi], when);
    return true;
  }
  const source = ac.createBufferSource();
  source.buffer = recorded.buffer;
  source.playbackRate.value = recorded.rate;
  const gain = ac.createGain();
  gain.gain.value = SAMPLE_GAIN * tilt(midi);
  source.connect(gain).connect(sampleOutput);
  source.start(when);
  return true;
}

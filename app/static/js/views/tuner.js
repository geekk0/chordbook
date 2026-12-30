import { pluck } from '../audio.js';
import { h } from '../dom.js';
import { load, save } from '../storage.js';
import { TUNINGS, noteName } from '../tunings.js';

const TUNING_KEY = 'chordbook.tuning';
const REPEAT_MS = 2800; // a plucked note has mostly died away by then
const ALL_GAP_MS = 1100;
const FLASH_MS = 700;
const ORDINAL = ['6th', '5th', '4th', '3rd', '2nd', '1st']; // lowest string first

export function mount(root) {
  const saved = load(TUNING_KEY, 'standard');
  let tuning = TUNINGS.find((t) => t.id === saved) ?? TUNINGS[0];
  let repeat = false;
  let selected = -1; // the string that repeats
  let timers = [];
  let repeater = null;

  const status = h('p', { class: 'muted status', 'aria-live': 'polite', text: 'Tap a string to hear it.' });
  const grid = h('div', { class: 'strings' });
  let buttons = [];

  const stopAll = () => {
    timers.forEach(clearTimeout);
    timers = [];
    clearInterval(repeater);
    repeater = null;
  };

  const mark = (index) => buttons.forEach((b, i) => b.classList.toggle('playing', i === index));

  const sound = async (index) => {
    const ok = await pluck(tuning.midi[index]);
    if (!ok) status.textContent = 'Sound is not available in this browser.';
    return ok;
  };

  const play = (index) => {
    stopAll();
    selected = index;
    mark(index);
    sound(index);
    if (repeat) repeater = setInterval(() => sound(index), REPEAT_MS);
    else timers.push(setTimeout(() => mark(-1), FLASH_MS));
  };

  const playAll = () => {
    stopAll();
    selected = -1;
    tuning.midi.forEach((_, i) => {
      timers.push(
        setTimeout(() => {
          mark(i);
          sound(i);
        }, i * ALL_GAP_MS),
      );
    });
    timers.push(setTimeout(() => mark(-1), tuning.midi.length * ALL_GAP_MS));
  };

  const render = () => {
    stopAll();
    selected = -1;
    buttons = tuning.midi.map((midi, i) => {
      const { name, octave } = noteName(midi, tuning.flats);
      return h(
        'button',
        {
          type: 'button',
          class: 'string',
          'aria-label': `${ORDINAL[i]} string, ${name} ${octave}`,
          onclick: () => play(i),
        },
        h('span', { class: 'note', text: name }),
        h('span', { class: 'octave', text: `${name}${octave}` }),
        h('span', { class: 'which', text: `${ORDINAL[i]} string` }),
      );
    });
    grid.replaceChildren(...buttons);
  };

  const picker = h(
    'select',
    {
      'aria-label': 'Tuning',
      onchange: () => {
        tuning = TUNINGS.find((t) => t.id === picker.value);
        save(TUNING_KEY, tuning.id);
        status.textContent = 'Tap a string to hear it.';
        render();
      },
    },
    TUNINGS.map((t) =>
      h('option', {
        value: t.id,
        selected: t.id === tuning.id,
        text: `${t.name} (${t.midi.map((m) => noteName(m, t.flats).name).join(' ')})`,
      }),
    ),
  );
  const repeatBox = h('input', {
    type: 'checkbox',
    onchange: () => {
      repeat = repeatBox.checked;
      if (!repeat) stopAll();
      else if (selected >= 0) play(selected);
    },
  });

  render();
  root.append(
    h(
      'main',
      { class: 'page tuner' },
      h(
        'header',
        { class: 'topbar' },
        h('a', { href: '#/', class: 'icon', 'aria-label': 'Back to the library', text: '←' }),
        h('h1', { text: 'Tuner' }),
      ),
      h('div', { class: 'searchbar' }, picker),
      grid,
      h(
        'div',
        { class: 'tuner-tools' },
        h('label', { class: 'check' }, repeatBox, 'Repeat the note'),
        h('button', { type: 'button', class: 'primary', text: 'Play all strings', onclick: playAll }),
      ),
      status,
    ),
  );
  return stopAll;
}

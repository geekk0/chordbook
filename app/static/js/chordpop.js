// The chord diagram shown when pointing at a chord (like Ultimate Guitar does): which frets to
// press. Built with the DOM only (createElementNS/setAttribute); the look is in app.css.
import { h } from './dom.js';

const NS = 'http://www.w3.org/2000/svg';
const STRINGS = 6;
const ROWS = 5;
const LEFT = 26;
const STRING_GAP = 13;
const TOP = 30;
const ROW_HEIGHT = 18;
const WIDTH = LEFT * 2 + STRING_GAP * (STRINGS - 1);
const HEIGHT = TOP + ROWS * ROW_HEIGHT + 10;

function svg(tag, attributes = {}) {
  const el = document.createElementNS(NS, tag);
  for (const [name, value] of Object.entries(attributes)) el.setAttribute(name, String(value));
  return el;
}

const stringX = (string) => LEFT + string * STRING_GAP;

// Diagram of a shape: { frets: [6 x (null|0|n)], barre: null|{fret, first_string, last_string} }.
export function diagram(shape) {
  const frets = shape.frets;
  const fretted = frets.filter((f) => f > 0);
  // Shapes high on the neck are drawn from their lowest fret, labelled like "5fr".
  const base = fretted.length && Math.max(...fretted) > ROWS ? Math.min(...fretted) : 1;
  const picture = svg('svg', {
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    width: WIDTH * 1.4,
    height: HEIGHT * 1.4,
    role: 'img',
    'aria-label': `Fingering ${frets.map((f) => (f === null ? 'x' : f)).join(' ')}`,
  });

  for (let row = 0; row <= ROWS; row++) {
    const y = TOP + row * ROW_HEIGHT;
    picture.append(
      svg('line', {
        class: row === 0 && base === 1 ? 'pop-nut' : 'pop-grid',
        x1: stringX(0),
        x2: stringX(STRINGS - 1),
        y1: y,
        y2: y,
      }),
    );
  }
  for (let s = 0; s < STRINGS; s++) {
    picture.append(
      svg('line', { class: 'pop-grid', x1: stringX(s), x2: stringX(s), y1: TOP, y2: TOP + ROWS * ROW_HEIGHT }),
    );
  }
  if (base > 1) {
    const label = svg('text', { class: 'pop-label', x: 0, y: TOP + ROW_HEIGHT * 0.68 });
    label.textContent = `${base}fr`;
    picture.append(label);
  }

  frets.forEach((fret, s) => {
    const x = stringX(s);
    if (fret === null) {
      for (const [a, b] of [
        [-4, 4],
        [4, -4],
      ]) {
        picture.append(svg('line', { class: 'pop-mark', x1: x - 4, y1: TOP - 14 + a + 4, x2: x + 4, y2: TOP - 14 + b + 4 }));
      }
    } else if (fret === 0) {
      picture.append(svg('circle', { class: 'pop-mark pop-open', cx: x, cy: TOP - 10, r: 4 }));
    }
  });

  const rowCentre = (fret) => TOP + (fret - base + 0.5) * ROW_HEIGHT;
  const barre = shape.barre;
  if (barre) {
    const x1 = stringX(barre.first_string) - 5;
    picture.append(
      svg('rect', {
        class: 'pop-dot',
        x: x1,
        y: rowCentre(barre.fret) - 6,
        width: stringX(barre.last_string) + 5 - x1,
        height: 12,
        rx: 6,
      }),
    );
  }
  frets.forEach((fret, s) => {
    if (!fret) return;
    if (barre && fret === barre.fret && s >= barre.first_string && s <= barre.last_string) return;
    picture.append(svg('circle', { class: 'pop-dot', cx: stringX(s), cy: rowCentre(fret), r: 6 }));
  });
  return picture;
}

let pop = null;

function element() {
  if (!pop) {
    pop = h('div', { class: 'chord-pop', role: 'tooltip' });
    pop.hidden = true;
    document.body.append(pop);
  }
  return pop;
}

export function showChord(anchor, name, shape) {
  const box = element();
  box.replaceChildren(
    h('div', { class: 'pop-title', text: name }),
    shape.frets ? diagram(shape) : h('div', { class: 'muted', text: 'No diagram' }),
  );
  box.hidden = false;
  const a = anchor.getBoundingClientRect();
  const { width, height } = box.getBoundingClientRect();
  const left = Math.min(Math.max(8, a.left + a.width / 2 - width / 2), innerWidth - width - 8);
  const above = a.top - height - 8;
  const top = above >= 8 ? above : a.bottom + 8;
  box.style.left = `${left}px`;
  box.style.top = `${top}px`;
}

export function hideChord() {
  if (pop) pop.hidden = true;
}

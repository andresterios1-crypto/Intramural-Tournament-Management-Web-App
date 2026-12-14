// Small helpers every screen uses.

// Every screen is a function in here: Screens.tournaments(params) etc.
const Screens = {};

// The signed-in user ({id, name, is_admin}) or null
let currentUser = null;
let demoMode = false;

// Make an element. Text always goes in as plain text (never HTML), so names
// people type can't inject code into the page.
//   el('button', {className: 'primary', onclick: save}, 'Save')
function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'className' || key === 'textContent' || key === 'value') node[key] = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

// Call the server. Throws an Error with the server's message if it says no.
async function api(path, method = 'GET', data) {
  const options = { method, headers: {} };
  if (method !== 'GET') {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(data ?? {});
  }
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== '/api/login') {
    currentUser = null;
    go('#/login');
  }
  if (!response.ok) throw new Error(body.error || 'Something went wrong');
  return body;
}

// Short message at the bottom of the screen
let toastTimer;
function toast(message, isError = false) {
  const box = document.getElementById('toast');
  box.textContent = message;
  box.className = 'show' + (isError ? ' error' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (box.className = ''), 3500);
}

// Run an action from a button and show any error, then optionally redraw
async function attempt(action, successMessage) {
  try {
    const result = await action();
    if (successMessage) toast(successMessage);
    return result;
  } catch (error) {
    toast(error.message, true);
    return undefined;
  }
}

function go(hash) {
  if (location.hash === hash) render();
  else location.hash = hash;
}

function formatTime(value) {
  if (!value) return 'Time TBD';
  const date = new Date(value);
  return date.toLocaleString([], { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

function badge(text, kind = text) {
  return el('span', { className: 'badge badge-' + kind }, text);
}

const STATUS_LABEL = {
  open: 'Registration open',
  closed: 'Registration closed',
  published: 'Bracket published',
  finished: 'Finished',
};

function table(headers, rows) {
  return el('table', {},
    el('thead', {}, el('tr', {}, headers.map(h => el('th', {}, h)))),
    el('tbody', {}, rows.map(cells => el('tr', {}, cells.map(c => el('td', {}, c ?? '—'))))));
}

function card(...children) {
  return el('section', { className: 'card' }, ...children);
}

function emptyNote(text) {
  return el('p', { className: 'muted' }, text);
}

function scoreFields(game, values) {
  return el('div', { className: 'score-fields' },
    el('label', {}, game.team1, el('input', {
      name: 'score1', type: 'number', min: 0, max: 9999, value: values?.score1 ?? '', required: true,
    })),
    el('label', {}, game.team2, el('input', {
      name: 'score2', type: 'number', min: 0, max: 9999, value: values?.score2 ?? '', required: true,
    })));
}

function scoreContext(game) {
  return { team1_id: game.team1_id, team2_id: game.team2_id, result_token: game.result_token };
}

function scorePayload(game, fields) {
  return { ...scoreContext(game), score1: Number(fields.score1), score2: Number(fields.score2) };
}

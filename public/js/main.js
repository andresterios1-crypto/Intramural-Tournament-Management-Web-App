// Picks which screen to show from the address bar (#/team/5 -> Screens.team({id: '5'}))
// and draws the top bar.

const CLAIM_ROUTE = /^#\/claim\/([\w-]{43})$/;
const ROUTES = [
  [/^#\/login$/, 'login'],
  [CLAIM_ROUTE, 'claim', ['code']],
  [/^#\/tournaments(\?.*)?$/, 'tournaments'],
  [/^#\/t\/(\d+)$/, 'tournament', ['id']],
  [/^#\/team\/(\d+)$/, 'team', ['id']],
  [/^#\/invite\/([\w-]+)$/, 'invite', ['code']],
  [/^#\/my$/, 'my'],
  [/^#\/admin$/, 'admin'],
  [/^#\/admin\/(teams|sports|users)$/, 'admin', ['section']],
  [/^#\/admin\/(tournaments)\/(\d+)(?:\/(overview|teams|bracket|games|settings))?$/, 'admin',
    ['section', 'id', 'view']],
];

const screenBox = document.getElementById('screen');
let timers = [];      // live-refresh timers of the current screen, stopped when you leave it
let drawCount = 0;    // ignores slow responses from a screen you already left

function drawTopBar() {
  const bar = document.getElementById('topbar');
  bar.hidden = !currentUser;
  if (!currentUser) return;
  document.getElementById('demo-indicator').hidden = !demoMode;
  document.getElementById('welcome').textContent = `Welcome ${currentUser.name.split(' ')[0]}!`;
  const link = (href, text) => el('a', { href, className: location.hash.startsWith(href) ? 'active' : '' }, text);
  document.getElementById('nav').replaceChildren(...[
    currentUser.captain_view ? null : link('#/tournaments', 'Tournaments'),
    link('#/my', 'My Teams'),
    currentUser.is_admin ? link('#/admin', 'Admin') : null,
  ].filter(Boolean));
}

async function render() {
  const thisDraw = ++drawCount;
  timers.forEach(clearInterval);
  timers = [];

  let hash = location.hash || '#/tournaments';
  if (!currentUser && hash !== '#/login' && !CLAIM_ROUTE.test(hash)) {
    // remember invite links etc. so we go there after signing in
    sessionStorage.setItem('afterLogin', hash);
    hash = '#/login';
    history.replaceState(null, '', hash);
  }
  if (currentUser && hash === '#/login') {
    hash = '#/tournaments';
    history.replaceState(null, '', hash);
  }
  if (currentUser?.captain_view && /^#\/(tournaments|t\/)/.test(hash)) {
    hash = '#/my';
    history.replaceState(null, '', hash);
  }
  const oldManagement = hash.match(/^#\/manage\/(\d+)$/) || hash.match(/^#\/admin\/tournaments\/(\d+)\/organizers$/);
  if (oldManagement) {
    hash = adminTournamentPath(oldManagement[1], 'teams');
    history.replaceState(null, '', hash);
  }

  const match = ROUTES.map(([pattern, name, keys = []]) => {
    const found = hash.match(pattern);
    return found && { name, params: Object.fromEntries(keys.map((key, i) => [key, found[i + 1]])) };
  }).find(Boolean);

  document.body.classList.toggle('admin-view', match?.name === 'admin' && !!currentUser?.is_admin);
  drawTopBar();
  if (!match) {
    screenBox.replaceChildren(el('div', { className: 'card' }, el('h2', {}, 'Page not found'),
      el('a', { href: '#/tournaments' }, 'Back to tournaments')));
    return;
  }

  screenBox.replaceChildren(el('p', { className: 'muted loading' }, 'Loading…'));
  try {
    const keepAlive = timer => (thisDraw === drawCount ? timers.push(timer) : clearInterval(timer));
    const view = await Screens[match.name](match.params, keepAlive);
    if (thisDraw === drawCount) screenBox.replaceChildren(view);
  } catch (error) {
    if (thisDraw === drawCount && (currentUser || match.name === 'claim')) {
      screenBox.replaceChildren(el('div', { className: 'card' }, el('h2', {}, 'Something went wrong'),
        el('p', {}, error.message), currentUser ? el('a', { href: '#/tournaments' }, 'Back to tournaments')
          : el('a', { href: '#/login' }, 'Sign in')));
    }
  }
  window.scrollTo(0, 0);
}

document.getElementById('signOut').addEventListener('click', async () => {
  await api('/api/logout', 'POST').catch(() => {});
  currentUser = null;
  go('#/login');
});

window.addEventListener('hashchange', render);

// on page load: are we already signed in?
(async () => {
  try {
    const response = await fetch('/api/me');
    currentUser = response.ok ? await response.json() : null;
    demoMode = currentUser?.demo_mode ?? (await api('/api/site')).demo_mode;
  } catch (_) {
    currentUser = null;
  }
  render();
})();

// Sign in and sign up (one screen, two tabs)

Screens.login = async function () {
  let mode = 'login';
  const message = el('p', { className: 'form-error' });
  const nameRow = el('label', {}, 'Your name', el('input', { name: 'name', autocomplete: 'name', maxlength: 60 }));
  const submit = el('button', { type: 'submit', className: 'primary wide' }, 'Sign in');
  const passwordInput = el('input', { name: 'password', type: 'password', required: true, autocomplete: 'current-password' });

  const tournaments = demoMode ? await api('/api/demo/registration') : [];
  const persona = el('select', { name: 'persona', onchange: () => setMode(mode) },
    ['Player', 'Captain', 'Admin'].map(label => el('option', { value: label.toLowerCase() }, label)));
  const teamName = el('input', { name: 'team_name', maxlength: 40 });
  const tournament = el('select', { name: 'tournament_id' },
    tournaments.map(t => el('option', { value: t.id }, t.name)));
  const personaRow = el('label', {}, 'Demo persona', persona);
  const teamRow = el('label', {}, 'Team name', teamName);
  const tournamentRow = el('label', {}, 'Open tournament', tournament);
  const form = el('form', { className: 'stack', onsubmit: send },
    nameRow, demoMode ? [personaRow, teamRow, tournamentRow] : null,
    el('label', {}, 'Username', el('input', { name: 'username', required: true, autocomplete: 'username', maxlength: 30 })),
    el('label', {}, 'Password', passwordInput),
    message,
    submit);

  const loginTab = el('button', { type: 'button', className: 'tab active', onclick: () => setMode('login') }, 'Sign in');
  const signupTab = el('button', { type: 'button', className: 'tab', onclick: () => setMode('signup') }, 'Create account');

  function setMode(next) {
    mode = next;
    const picking = demoMode && mode === 'signup';
    personaRow.hidden = persona.disabled = !picking;
    const captain = picking && persona.value === 'captain';
    teamRow.hidden = tournamentRow.hidden = teamName.disabled = tournament.disabled = !captain;
    teamName.required = tournament.required = captain;
    loginTab.classList.toggle('active', mode === 'login');
    signupTab.classList.toggle('active', mode === 'signup');
    nameRow.hidden = mode === 'login';
    nameRow.querySelector('input').required = mode === 'signup';
    passwordInput.autocomplete = mode === 'login' ? 'current-password' : 'new-password';
    passwordInput.minLength = mode === 'signup' ? 8 : 0;
    submit.textContent = mode === 'login' ? 'Sign in' : 'Create account';
    message.textContent = '';
  }

  async function send(event) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    submit.disabled = true;
    try {
      currentUser = await api(mode === 'login' ? '/api/login' : '/api/signup', 'POST', data);
      // go back to where they were headed (an invite link, for example)
      const next = sessionStorage.getItem('afterLogin') || '#/tournaments';
      sessionStorage.removeItem('afterLogin');
      go(next);
    } catch (error) {
      message.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  }

  setMode('login');
  return el('div', { className: 'login-page' },
    el('div', { className: 'login-card' },
      el('h1', {}, 'IM Tournaments'),
      demoMode ? el('p', { className: 'demo-label' }, 'Demo workspace')
        : el('p', { className: 'muted' }, 'Find intramural tournaments, register your team, and follow the bracket.'),
      el('div', { className: 'tabs' }, loginTab, signupTab),
      form,
      demoMode ? null : el('p', { className: 'login-demo' },
        el('a', { href: 'https://intramural-tournament-demo.pages.dev' }, 'Open the demo workspace'))));
};

Screens.claim = async function ({ code }) {
  const path = '/api/claims/' + encodeURIComponent(code);
  const player = await api(path);
  const message = el('p', { className: 'form-error', role: 'alert' });
  const heading = el('h2', {}, `Claim your spot on ${player.team}`);
  const tournament = el('p', {}, player.tournament);
  if (currentUser) {
    const signOut = el('button', { className: 'primary', onclick: async () => {
      signOut.disabled = true;
      try {
        await api('/api/logout', 'POST');
        currentUser = null;
        go('#/claim/' + code);
      } catch (error) {
        message.textContent = error.message;
        signOut.disabled = false;
      }
    } }, 'Sign out to continue');
    return el('div', { className: 'narrow' }, card(heading, tournament,
      el('p', {}, `You're signed in as ${currentUser.username}. Sign out to set up the invited player's login.`),
      signOut, message));
  }

  const submit = el('button', { type: 'submit', className: 'primary wide' }, 'Claim account');
  const form = el('form', { className: 'stack', onsubmit: async event => {
    event.preventDefault();
    submit.disabled = true;
    message.textContent = '';
    try {
      const result = await api(path, 'POST', Object.fromEntries(new FormData(form)));
      currentUser = result.user;
      sessionStorage.removeItem('afterLogin');
      history.replaceState(null, '', '#/team/' + result.team_id);
      render();
    } catch (error) {
      message.textContent = error.message;
      submit.disabled = false;
    }
  } },
    el('label', {}, 'Your name', el('input', {
      name: 'name', value: player.name, autocomplete: 'name', maxlength: 60, required: true,
    })),
    el('label', {}, 'Username', el('input', {
      name: 'username', value: player.suggested_username, autocomplete: 'username',
      pattern: '[A-Za-z0-9_]{3,30}', maxlength: 30, required: true,
    })),
    el('label', {}, 'Password (at least 8 characters)', el('input', {
      name: 'password', type: 'password', autocomplete: 'new-password', minlength: 8, required: true,
    })),
    message, submit);
  return el('div', { className: 'narrow' }, card(heading, tournament, form));
};

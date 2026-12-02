// Sign in and sign up (one screen, two tabs)

Screens.login = function () {
  let mode = 'login';
  const message = el('p', { className: 'form-error' });
  const nameRow = el('label', {}, 'Your name', el('input', { name: 'name', autocomplete: 'name', maxlength: 60 }));
  const submit = el('button', { type: 'submit', className: 'primary wide' }, 'Sign in');
  const passwordInput = el('input', { name: 'password', type: 'password', required: true, autocomplete: 'current-password' });

  const form = el('form', { className: 'stack', onsubmit: send },
    nameRow,
    el('label', {}, 'Username', el('input', { name: 'username', required: true, autocomplete: 'username', maxlength: 30 })),
    el('label', {}, 'Password', passwordInput),
    message,
    submit);

  const loginTab = el('button', { type: 'button', className: 'tab active', onclick: () => setMode('login') }, 'Sign in');
  const signupTab = el('button', { type: 'button', className: 'tab', onclick: () => setMode('signup') }, 'Create account');

  function setMode(next) {
    mode = next;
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
      el('p', { className: 'muted' }, 'Find intramural tournaments, register your team, and follow the bracket.'),
      el('div', { className: 'tabs' }, loginTab, signupTab),
      form));
};

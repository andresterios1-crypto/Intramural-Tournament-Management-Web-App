// Admin workspace for tournaments, teams, sports, and users.

const ADMIN_SECTIONS = {
  tournaments: 'Tournaments', teams: 'Teams', sports: 'Sports', users: 'Users',
};
const ADMIN_TOURNAMENT_VIEWS = {
  overview: 'Overview', teams: 'Entries', bracket: 'Bracket', games: 'Schedule & results', settings: 'Settings',
};

function adminTournamentPath(id, view = 'overview') {
  return '#/admin/tournaments/' + id + (view === 'overview' ? '' : '/' + view);
}

function adminNavLink(href, label, selected) {
  return el('a', { href, 'aria-current': selected ? 'page' : null }, label);
}

function adminPanel(title, ...children) {
  return el('section', { className: 'admin-panel' }, el('h3', {}, title), ...children);
}

function adminTeamStatus(team) {
  const label = team.status[0].toUpperCase() + team.status.slice(1);
  return badge(label, team.status);
}

function adminTeamCount(count) {
  return count + (count === 1 ? ' team' : ' teams');
}

function adminForm(fields, label, save, success, next = () => go(location.hash)) {
  const feedback = el('p', { className: 'form-error', role: 'alert', hidden: true });
  const submit = el('button', { type: 'submit', className: 'primary' }, label);
  const form = el('form', { className: 'stack admin-form', onsubmit: async event => {
    event.preventDefault();
    feedback.hidden = true;
    submit.disabled = true;
    try {
      const result = await save(Object.fromEntries(new FormData(form)));
      if (form.isConnected) {
        toast(success);
        form.closest('dialog')?.close();
        next(result);
      }
    } catch (error) {
      feedback.textContent = error.message;
      feedback.hidden = false;
    } finally {
      submit.disabled = false;
    }
  } }, fields, feedback, el('div', { className: 'actions' }, submit));
  return form;
}

function openAdminDialog(title, form) {
  const dialog = el('dialog', { className: 'admin-dialog admin-panel', 'aria-labelledby': 'admin-dialog-title' },
    el('div', { className: 'admin-heading' },
      el('h3', { id: 'admin-dialog-title' }, title),
      el('button', { type: 'button', onclick: () => dialog.close() }, 'Cancel')),
    form);
  dialog.addEventListener('close', () => dialog.remove(), { once: true });
  document.querySelector('.admin-workspace').append(dialog);
  dialog.showModal();
}

async function adminAction(button, save, success, next = () => go(location.hash)) {
  const start = location.hash;
  button.disabled = true;
  try {
    if (await attempt(save, success) && location.hash === start) next();
  } finally {
    button.disabled = false;
  }
}

function adminTournamentForm(sports, tournament) {
  const locked = ['published', 'finished'].includes(tournament?.status);
  const name = el('input', { name: 'name', value: tournament?.name, required: true, maxlength: 60 });
  const sport = el('select', { name: 'sport_id', required: true, disabled: locked },
    sports.map(s => el('option', { value: s.id, selected: s.id === tournament?.sport_id }, s.name)));
  const size = el('select', { name: 'bracket_size', disabled: locked },
    [4, 8].map(n => el('option', { value: n, selected: n === tournament?.bracket_size }, n + ' teams')));
  const description = el('textarea', { name: 'description', maxlength: 500, rows: 3 }, tournament?.description);
  const fields = [
    el('label', {}, 'Tournament name', name),
    el('div', { className: 'admin-form-pair' },
      el('label', {}, 'Sport', sport), el('label', {}, 'Bracket size', size)),
    locked ? emptyNote('Sport and bracket size are locked after publishing.') : null,
    el('label', {}, 'Location (optional)',
      el('input', { name: 'location', value: tournament?.location, maxlength: 60 })),
    el('label', {}, 'Description (optional)', description),
  ];
  return adminForm(fields, tournament ? 'Save changes' : 'Create tournament', data => {
    const payload = {
      ...data,
      sport_id: Number(sport.value),
      bracket_size: Number(size.value),
    };
    return tournament
      ? api('/api/admin/tournaments/' + tournament.id, 'PUT', payload)
      : api('/api/admin/tournaments', 'POST', payload);
  }, tournament ? 'Tournament saved' : 'Tournament created',
  result => go(tournament ? location.hash : adminTournamentPath(result.id)));
}

function adminTournamentList(tournaments, sports, selected) {
  const results = el('div', { className: 'admin-tournament-results' });
  const search = el('input', { type: 'search', placeholder: 'Search tournaments…',
    'aria-label': 'Search tournaments', oninput: showMatches });
  function showMatches() {
    const term = search.value.trim().toLowerCase();
    const matches = tournaments.filter(t =>
      [t.name, t.sport, t.location].some(value => value?.toLowerCase().includes(term)));
    results.replaceChildren(...(matches.length ? matches.map(t => el('a', {
      href: adminTournamentPath(t.id), className: 'admin-tournament-item',
      'aria-current': t.id === selected?.id ? 'page' : null,
    },
      el('span', { className: 'admin-tournament-name' }, t.name),
      el('span', { className: 'admin-subtle' }, t.sport + ' · ' + adminTeamCount(t.teams)),
      badge(STATUS_LABEL[t.status], t.status),
      el('span', { className: 'admin-chevron', 'aria-hidden': 'true' }, '›')))
      : [emptyNote(tournaments.length ? 'No tournaments match that search.' : 'No tournaments yet.')]));
  }
  showMatches();
  const create = sports.length
    ? el('button', { type: 'button', className: 'primary', onclick: () =>
      openAdminDialog('Create tournament', adminTournamentForm(sports)) }, '+ Create tournament')
    : el('a', { href: '#/admin/sports' }, 'Add a sport first');
  return el('section', { className: 'admin-tournament-list', 'aria-label': 'Tournament list' },
    el('div', { className: 'admin-heading' }, el('h2', {}, 'Tournaments'), create),
    tournaments.length ? search : null, results);
}

async function openCaptainTransfer(button, team) {
  button.disabled = true;
  try {
    const roster = await attempt(() => api('/api/teams/' + team.id));
    if (!roster || !button.isConnected) return;
    const eligible = roster.members.filter(member => !member.is_captain && !member.is_disabled);
    if (!eligible.length) {
      openAdminDialog('Transfer captaincy', emptyNote('This team has no other active, confirmed players.'));
      return;
    }
    const select = el('select', { name: 'user_id', required: true },
      el('option', { value: '' }, 'Select a teammate'),
      eligible.map(member => el('option', { value: member.id }, member.name + ' (@' + member.username + ')')));
    openAdminDialog('Transfer captaincy for ' + team.name,
      adminForm(el('label', {}, 'New captain', select), 'Transfer captaincy',
        data => api('/api/admin/teams/' + team.id + '/captain', 'PUT', { user_id: Number(data.user_id) }),
        'Captaincy transferred'));
  } finally {
    button.disabled = false;
  }
}

function adminTeamCards(teams, showTournament, review = false) {
  function changeStatus(team, status, label, className) {
    return el('button', { type: 'button', className, onclick: event => {
      adminAction(event.currentTarget, () => api('/api/admin/teams/' + team.id + '/status', 'POST', { status }),
        team.name + ' is now ' + status);
    } }, label);
  }
  if (!teams.length) return emptyNote('No teams have registered yet.');
  return el('div', { className: 'admin-card-grid' }, teams.map(team =>
    el('article', { className: 'admin-panel' },
      el('div', { className: 'admin-heading' },
        el('h3', {}, el('a', { href: '#/team/' + team.id }, team.name)), adminTeamStatus(team)),
      showTournament ? el('p', { className: 'admin-team-tournament' },
        el('a', { href: adminTournamentPath(team.tournament_id) }, team.tournament),
        el('span', { className: 'admin-subtle' }, team.sport)) : null,
      el('dl', { className: 'admin-team-facts' },
        el('div', {}, el('dt', {}, 'Captain'), el('dd', {}, team.captain)),
        el('div', {}, el('dt', {}, 'Roster'), el('dd', {}, team.players + ' / ' + team.max_roster))),
      el('div', { className: 'actions' },
        review && team.status !== 'approved' ? changeStatus(team, 'approved', 'Approve', 'primary') : null,
        review && team.status !== 'rejected' ? changeStatus(team, 'rejected', 'Reject', 'danger') : null,
        review && team.status !== 'pending' ? changeStatus(team, 'pending', 'Mark pending') : null,
        el('button', { type: 'button', className: 'admin-outline', onclick: event =>
          openCaptainTransfer(event.currentTarget, team) }, 'Transfer captaincy')))));
}

function adminTournamentDetails(tournament, teams, sports, view, competition) {
  const root = { className: 'admin-detail', 'aria-label': 'Tournament details' };
  if (!tournament) return el('section', root, el('h2', {}, 'No tournament selected'),
    emptyNote('Create a tournament to manage its entries and bracket here.'));

  const header = el('header', { className: 'admin-detail-header' },
    el('h2', {}, tournament.name),
    el('div', { className: 'admin-detail-meta' },
      el('div', {}, tournament.sport, el('span', { 'aria-hidden': 'true' }, '·'), adminTeamCount(tournament.teams)),
      badge(STATUS_LABEL[tournament.status], tournament.status)),
    el('nav', { className: 'admin-tournament-tabs', 'aria-label': 'Tournament' },
      Object.entries(ADMIN_TOURNAMENT_VIEWS).map(([key, label]) =>
        adminNavLink(adminTournamentPath(tournament.id, key), label, key === view))));

  let content;
  switch (view) {
    case 'teams':
      content = adminEntries(tournament, teams);
      break;
    case 'bracket':
      content = adminBracket(competition);
      break;
    case 'games':
      content = adminGames(competition);
      break;
    case 'settings':
      content = el('div', { className: 'admin-content-stack' },
        adminPanel('Tournament details', adminTournamentForm(sports, tournament)),
        adminPanel('Delete tournament',
          el('p', { className: 'admin-subtle' }, 'Deleting this tournament also deletes its teams and games.'),
          el('button', { type: 'button', className: 'danger', onclick: event => {
            if (confirm('Delete ' + tournament.name + '? Its teams and games are deleted too.')) {
              adminAction(event.currentTarget, () => api('/api/admin/tournaments/' + tournament.id, 'DELETE'),
                'Tournament deleted', () => go('#/admin'));
            }
          } }, 'Delete tournament')));
      break;
    default:
      content = el('div', { className: 'admin-content-stack' },
        el('div', { className: 'admin-overview-grid' },
          adminPanel('Teams (' + teams.length + ')', teams.length ? el('ul', { className: 'admin-summary-list' },
            teams.map(team => el('li', { className: 'admin-summary-row' },
              el('a', { href: '#/team/' + team.id }, team.name), adminTeamStatus(team))))
            : emptyNote('No teams have registered yet.')),
          adminPanel('Rosters', teams.length ? el('ul', { className: 'admin-summary-list' },
            teams.map(team => el('li', { className: 'admin-summary-row' },
              el('span', {}, team.name), el('span', { className: 'admin-roster-count' },
                team.players + ' / ' + team.max_roster))))
            : emptyNote('Roster sizes will appear here.'))),
        el('div', { className: 'admin-overview-links' },
          el('a', { href: '#/t/' + tournament.id }, 'View tournament'),
          el('a', { href: adminTournamentPath(tournament.id, 'teams') }, 'Review entries'),
          el('a', { href: adminTournamentPath(tournament.id, 'games') }, 'Review results')));
  }
  return el('section', root, header, content);
}

function adminSportForm(sport) {
  return adminForm([
    el('label', {}, 'Sport name', el('input', { name: 'name', value: sport?.name, required: true, maxlength: 40 })),
    el('div', { className: 'admin-form-pair' },
      el('label', {}, 'Minimum roster', el('input', { name: 'min_roster', type: 'number', min: 1, max: 50,
        value: sport?.min_roster, required: true })),
      el('label', {}, 'Maximum roster', el('input', { name: 'max_roster', type: 'number', min: 1, max: 50,
        value: sport?.max_roster, required: true }))),
  ], sport ? 'Save changes' : 'Add sport', data => api(
    sport ? '/api/admin/sports/' + sport.id : '/api/admin/sports', sport ? 'PUT' : 'POST', data),
  sport ? 'Sport saved' : 'Sport added');
}

function adminSports(sports) {
  const add = el('button', { type: 'button', className: 'primary', onclick: () =>
    openAdminDialog('Add sport', adminSportForm()) }, '+ Add sport');
  return el('section', { className: 'admin-detail admin-directory' },
    el('div', { className: 'admin-heading' }, el('h2', {}, 'Sports'), add),
    sports.length ? el('div', { className: 'admin-card-grid' }, sports.map(sport => el('article', { className: 'admin-panel' },
      el('h3', {}, sport.name),
      el('dl', { className: 'admin-team-facts' },
        el('div', {}, el('dt', {}, 'Roster size'), el('dd', {}, sport.min_roster + '–' + sport.max_roster)),
        el('div', {}, el('dt', {}, 'Tournaments'), el('dd', {}, sport.tournaments))),
      el('div', { className: 'actions' },
        el('button', { type: 'button', className: 'admin-outline', onclick: () =>
          openAdminDialog('Edit sport', adminSportForm(sport)) }, 'Edit sport'),
        el('button', { type: 'button', className: 'danger', onclick: event => {
          if (confirm('Delete ' + sport.name + '?'))
            adminAction(event.currentTarget, () => api('/api/admin/sports/' + sport.id, 'DELETE'), 'Sport deleted');
        } }, 'Delete'))))) : emptyNote('No sports yet.'));
}

function adminUsers(users) {
  const results = el('div', { className: 'admin-card-grid' });
  const search = el('input', { type: 'search', placeholder: 'Search users…', 'aria-label': 'Search users',
    className: 'admin-user-search', oninput: showUsers });
  const add = currentUser.demo_mode ? el('button', { type: 'button', className: 'primary', onclick: () =>
    openAdminDialog('Create demo account', adminForm([
      el('label', {}, 'Name', el('input', { name: 'name', maxlength: 60, required: true, autocomplete: 'off' })),
      el('label', {}, 'Username', el('input', { name: 'username', maxlength: 30, pattern: '[A-Za-z0-9_]{3,30}',
        required: true, autocomplete: 'off' })),
      el('label', {}, 'Password', el('input', { name: 'password', type: 'password', minlength: 8, required: true,
        autocomplete: 'new-password' })),
    ], 'Create account', data => api('/api/admin/users', 'POST', data), 'Demo account created')) }, '+ Create account') : null;

  function roles(user) {
    if (user.is_admin) return ['Admin'];
    const assigned = [];
    if (user.is_captain) assigned.push('Captain');
    if (user.is_player || !assigned.length) assigned.push('Player');
    return assigned;
  }

  function permissionToggle(user, field, label, checked) {
    return el('label', { className: 'actions' },
      el('input', { type: 'checkbox', checked, disabled: user.id === currentUser.id,
        'aria-label': label + ' for ' + user.name, onchange: async event => {
          const input = event.currentTarget;
          input.disabled = true;
          const value = field === 'is_disabled' ? !input.checked : input.checked;
          const result = await attempt(() => api('/api/admin/users/' + user.id, 'PUT', { [field]: value }),
            field === 'is_disabled' && value ? 'Account suspended' : 'Access saved');
          if (result) {
            user[field] = value;
            input.closest('.admin-user').querySelector('.admin-user-roles').replaceChildren(...roleBadges(user));
          } else {
            input.checked = !input.checked;
          }
          input.disabled = false;
        } }), label);
  }

  function roleBadges(user) {
    const labels = roles(user).map(role => badge(role, role.toLowerCase()));
    if (user.is_disabled) labels.push(badge('Suspended', 'rejected'));
    return labels;
  }

  function showUsers() {
    const term = search.value.trim().toLowerCase();
    const matches = users.filter(user =>
      [user.name, user.username, ...roles(user)].some(value => value.toLowerCase().includes(term)));
    results.replaceChildren(...(matches.length ? matches.map(user => el('article', { className: 'admin-panel admin-user' },
      el('div', {},
        el('h3', {}, user.name), el('span', { className: 'admin-subtle' }, '@' + user.username),
        el('div', { className: 'admin-user-roles' }, roleBadges(user))),
      currentUser.demo_mode
        ? (user.is_admin ? null : permissionToggle(user, 'is_disabled', 'Active', !user.is_disabled))
        : permissionToggle(user, 'is_admin', 'Admin access', !!user.is_admin)))
      : [emptyNote('No users match that search.')]));
  }

  showUsers();
  return el('section', { className: 'admin-detail admin-directory' },
    el('div', { className: 'admin-heading' }, el('h2', {}, 'Users'), add),
    search, results);
}

Screens.admin = async function ({ section = 'tournaments', id, view = 'overview' }) {
  if (!currentUser.is_admin) return card(el('h2', {}, 'Admin access required'),
    el('a', { href: '#/tournaments' }, 'Back to tournaments'));

  const sidebar = el('aside', { className: 'admin-sidebar' }, el('h2', {}, 'Admin'),
    el('nav', { 'aria-label': 'Admin' }, Object.entries(ADMIN_SECTIONS).map(([key, label]) =>
      adminNavLink(key === 'tournaments' ? '#/admin' : '#/admin/' + key, label, key === section))));

  let content;
  switch (section) {
    case 'teams':
      content = el('section', { className: 'admin-detail admin-directory' }, el('h2', {}, 'Teams'),
        adminTeamCards(await api('/api/admin/teams'), true));
      break;
    case 'sports':
      content = adminSports(await api('/api/admin/sports'));
      break;
    case 'users':
      content = adminUsers(await api('/api/admin/users'));
      break;
    default: {
      const [tournaments, sports, teams] = await Promise.all([
        api('/api/admin/tournaments'), api('/api/admin/sports'), api('/api/admin/teams'),
      ]);
      const selected = id ? tournaments.find(t => t.id === Number(id)) : tournaments[0];
      const competition = selected && ['bracket', 'games'].includes(view)
        ? await api('/api/admin/tournaments/' + selected.id + '/competition') : null;
      content = [adminTournamentList(tournaments, sports, selected),
        id && !selected
          ? el('section', { className: 'admin-detail' }, el('h2', {}, 'Tournament not found'),
            el('a', { href: '#/admin' }, 'Back to tournaments'))
          : adminTournamentDetails(selected, teams.filter(t => t.tournament_id === selected?.id), sports, view, competition)];
      break;
    }
  }
  return el('div', { className: 'admin-workspace' + (section === 'tournaments' ? ' admin-split' : '') }, sidebar, content);
};

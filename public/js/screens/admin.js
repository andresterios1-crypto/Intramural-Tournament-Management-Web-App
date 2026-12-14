// Admin: sports, tournaments, teams, organizers, and users

Screens.admin = async function () {
  const [sports, tournaments, teams, users] = await Promise.all([
    api('/api/admin/sports'), api('/api/admin/tournaments'), api('/api/admin/teams'), api('/api/admin/users'),
  ]);
  const redraw = () => go('#/admin');
  const act = async (call, message) => { if (await attempt(call, message)) redraw(); };

  // --- sports ---
  const sportRows = sports.map(s => {
    const name = el('input', { value: s.name, maxlength: 40, 'aria-label': 'Sport name' });
    const min = el('input', { type: 'number', min: 1, max: 50, value: s.min_roster, className: 'score-input', 'aria-label': 'Min roster' });
    const max = el('input', { type: 'number', min: 1, max: 50, value: s.max_roster, className: 'score-input', 'aria-label': 'Max roster' });
    return [name, el('div', { className: 'actions' }, min, '–', max), s.tournaments,
      el('div', { className: 'actions' },
        el('button', { className: 'small', onclick: () => act(() => api('/api/admin/sports/' + s.id, 'PUT',
          { name: name.value, min_roster: Number(min.value), max_roster: Number(max.value) }), 'Sport saved') }, 'Save'),
        el('button', { className: 'small danger', onclick: () => {
          if (confirm(`Delete ${s.name}?`)) act(() => api('/api/admin/sports/' + s.id, 'DELETE'), 'Sport deleted');
        } }, 'Delete'))];
  });
  const newSport = el('form', { className: 'inline-form', onsubmit: e => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    act(() => api('/api/admin/sports', 'POST', { name: f.name, min_roster: Number(f.min), max_roster: Number(f.max) }), 'Sport added');
  } },
    el('input', { name: 'name', placeholder: 'New sport', required: true, maxlength: 40 }),
    el('input', { name: 'min', type: 'number', min: 1, max: 50, placeholder: 'Min', required: true, className: 'score-input' }),
    el('input', { name: 'max', type: 'number', min: 1, max: 50, placeholder: 'Max', required: true, className: 'score-input' }),
    el('button', { className: 'primary' }, 'Add sport'));

  // --- tournaments ---
  const sportSelect = () => el('select', { name: 'sport_id', required: true },
    sports.map(s => el('option', { value: s.id }, s.name)));
  const newTournament = el('form', { className: 'stack', onsubmit: async e => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    act(() => api('/api/admin/tournaments', 'POST', { ...f, sport_id: Number(f.sport_id), bracket_size: Number(f.bracket_size) }),
        'Tournament created. Now assign an organizer.');
  } },
    el('div', { className: 'inline-form' },
      el('input', { name: 'name', placeholder: 'Tournament name', required: true, maxlength: 60 }),
      sportSelect(),
      el('select', { name: 'bracket_size' }, el('option', { value: 4 }, '4 teams'), el('option', { value: 8 }, '8 teams'))),
    el('input', { name: 'location', placeholder: 'Location (optional)', maxlength: 60 }),
    el('textarea', { name: 'description', placeholder: 'Description (optional)', maxlength: 500, rows: 2 }),
    el('button', { className: 'primary' }, 'Create tournament'));

  const tournamentRows = tournaments.map(t => {
    const who = el('input', { placeholder: 'username', maxlength: 30, 'aria-label': 'Organizer username' });
    return [
      el('a', { href: '#/t/' + t.id }, t.name), t.sport, badge(STATUS_LABEL[t.status], t.status), t.teams,
      el('div', {},
        t.organizers.map(o => el('div', { className: 'actions' }, o.name,
          el('button', { className: 'small', 'aria-label': 'Remove organizer ' + o.name, onclick: () =>
            act(() => api(`/api/admin/tournaments/${t.id}/organizers/${o.id}`, 'DELETE'), 'Organizer removed') }, 'Remove'))),
        el('form', { className: 'actions', onsubmit: e => {
          e.preventDefault();
          act(() => api(`/api/admin/tournaments/${t.id}/organizers`, 'POST', { username: who.value }), 'Organizer assigned');
        } }, who, el('button', { className: 'small primary' }, 'Assign'))),
      el('button', { className: 'small danger', onclick: () => {
        if (confirm(`Delete ${t.name}? Its teams and games are deleted too.`))
          act(() => api('/api/admin/tournaments/' + t.id, 'DELETE'), 'Tournament deleted');
      } }, 'Delete'),
    ];
  });

  const teamRows = teams.map(t => [
    el('a', { href: '#/team/' + t.id }, t.name),
    el('a', { href: '#/manage/' + t.tournament_id }, t.tournament),
    t.sport, t.captain, `${t.players}/${t.max_roster}`, badge(t.status),
  ]);

  // --- users ---
  const userRows = users.map(u => [u.name, u.username,
    el('label', { className: 'actions' },
      el('input', { type: 'checkbox', checked: !!u.is_admin, disabled: u.id === currentUser.id,
        onchange: e => act(() => api('/api/admin/users/' + u.id, 'PUT', { is_admin: e.target.checked }), 'Saved') }),
      'Admin')]);

  return el('div', {},
    el('h2', {}, 'Admin'),
    card(el('h3', {}, 'Create a tournament'), newTournament),
    card(el('h3', {}, 'Tournaments'),
      el('div', { className: 'table-scroll' }, table(['Name', 'Sport', 'Status', 'Teams', 'Organizers', ''], tournamentRows))),
    card(el('h3', {}, 'Teams'),
      teamRows.length
        ? el('div', { className: 'table-scroll' }, table(['Team', 'Tournament', 'Sport', 'Captain', 'Roster', 'Status'], teamRows))
        : emptyNote('No teams have registered yet.')),
    card(el('h3', {}, 'Sports'),
      el('div', { className: 'table-scroll' }, table(['Sport', 'Roster size', 'Tournaments', ''], sportRows)), newSport),
    card(el('h3', {}, 'Users'), el('div', { className: 'table-scroll' }, table(['Name', 'Username', ''], userRows))));
};

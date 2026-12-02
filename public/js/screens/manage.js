// Organizer dashboard: approve teams, seed and publish the bracket, schedule games, record scores

Screens.manage = async function ({ id }) {
  const t = await api('/api/org/tournaments/' + id);
  const locked = t.status === 'published' || t.status === 'finished';
  const redraw = () => go('#/manage/' + id);
  const act = async (call, message) => { if (await attempt(call, message)) redraw(); };

  // --- registrations ---
  const registrationButton = locked ? null : el('button', {
    onclick: () => act(() => api(`/api/org/tournaments/${id}/registration`, 'POST', { open: t.status !== 'open' }),
                       t.status === 'open' ? 'Registration closed' : 'Registration opened'),
  }, t.status === 'open' ? 'Close registration' : 'Reopen registration');

  const setStatus = (team, status) =>
    act(() => api(`/api/org/teams/${team.id}/status`, 'POST', { status }), `${team.name}: ${status}`);

  const teamRows = t.teams.map(team => [
    el('a', { href: '#/team/' + team.id }, team.name), team.captain, `${team.players}/${t.max_roster}`, badge(team.status),
    locked ? '' : el('div', { className: 'actions' },
      team.status !== 'approved' ? el('button', { className: 'small primary', onclick: () => setStatus(team, 'approved') }, 'Approve') : null,
      team.status !== 'rejected' ? el('button', { className: 'small danger', onclick: () => setStatus(team, 'rejected') }, 'Reject') : null,
      team.status !== 'pending' ? el('button', { className: 'small', onclick: () => setStatus(team, 'pending') }, 'Undo') : null),
  ]);

  // --- seeding: put approved teams in order, then publish ---
  let seedBox = null;
  if (!locked) {
    const order = t.teams.filter(team => team.status === 'approved');
    const list = el('ol', { className: 'seed-list' });
    const drawList = () => list.replaceChildren(...order.map((team, i) =>
      el('li', {},
        el('span', {}, team.name),
        el('span', { className: 'actions' },
          el('button', { className: 'small', disabled: i === 0, 'aria-label': 'Move up',
            onclick: () => { [order[i - 1], order[i]] = [order[i], order[i - 1]]; drawList(); } }, '↑'),
          el('button', { className: 'small', disabled: i === order.length - 1, 'aria-label': 'Move down',
            onclick: () => { [order[i + 1], order[i]] = [order[i], order[i + 1]]; drawList(); } }, '↓')))));
    drawList();

    const needed = t.bracket_size / 2 + 1;
    const byes = t.bracket_size - order.length;
    seedBox = card(
      el('h3', {}, 'Seed and publish the bracket'),
      el('p', { className: 'muted' },
        `Order the approved teams (seed 1 at the top). A ${t.bracket_size}-team bracket needs ${needed}–${t.bracket_size} approved teams.` +
        (byes > 0 && order.length >= needed ? ` The top ${byes} seed${byes > 1 ? 's' : ''} will get a bye.` : '')),
      order.length ? list : emptyNote('Approve teams first.'),
      el('button', { className: 'primary', disabled: order.length < needed, onclick: () => {
        if (!confirm('Publish the bracket? Rosters and team entries lock once it is published.')) return;
        act(() => api(`/api/org/tournaments/${id}/publish`, 'POST', { team_ids: order.map(x => x.id) }), 'Bracket published!');
      } }, 'Publish bracket'));
  }

  // --- games: schedule them and enter final scores ---
  let gamesBox = null;
  if (locked) {
    const hasResults = t.games.some(g => !g.is_bye && g.winner_id);
    const rows = t.games.filter(g => !g.is_bye).map(g => {
      const ready = g.team1_id && g.team2_id;
      const s1 = el('input', { type: 'number', min: 0, className: 'score-input', value: g.score1 ?? '', 'aria-label': `${g.team1} score` });
      const s2 = el('input', { type: 'number', min: 0, className: 'score-input', value: g.score2 ?? '', 'aria-label': `${g.team2} score` });
      const when = el('input', { type: 'datetime-local', value: g.start_time ?? '' });
      const where = el('input', { placeholder: 'Location', value: g.location ?? '', maxlength: 60 });

      const scoreCell = ready
        ? el('div', { className: 'actions' }, s1, '–', s2,
            el('button', { className: 'small primary', onclick: () => {
              if (s1.value === '' || s2.value === '') return toast('Enter both scores', true);
              act(() => api(`/api/org/games/${g.id}/score`, 'PUT', { score1: Number(s1.value), score2: Number(s2.value) }),
                  'Result saved');
            } }, 'Save'),
            g.winner_id ? el('button', { className: 'small', onclick: () => {
              if (confirm('Clear this result?')) act(() => api(`/api/org/games/${g.id}/score`, 'DELETE'), 'Result cleared');
            } }, 'Clear') : null)
        : el('span', { className: 'muted' }, 'Waiting for teams');

      return [g.round_name,
        el('span', {}, g.team1 || 'TBD', ' vs ', g.team2 || 'TBD'),
        el('div', { className: 'actions' }, when, where,
          el('button', { className: 'small', onclick: () =>
            act(() => api(`/api/org/games/${g.id}`, 'PUT', { start_time: when.value, location: where.value }), 'Schedule saved') }, 'Save')),
        scoreCell];
    });

    gamesBox = card(
      el('h3', {}, 'Games'),
      el('p', { className: 'muted' },
        'Enter the final score. The winner moves into the next round right away. ' +
        "To fix a result after the next round was played, clear the later result first."),
      el('div', { className: 'table-scroll' }, table(['Round', 'Matchup', 'Schedule', 'Final score'], rows)),
      !hasResults && t.status === 'published' ? el('button', { onclick: () => {
        if (confirm('Unpublish the bracket? You can re-seed and publish again.'))
          act(() => api(`/api/org/tournaments/${id}/unpublish`, 'POST'), 'Bracket unpublished');
      } }, 'Unpublish bracket') : null);
  }

  return el('div', {},
    el('p', {}, el('a', { href: '#/t/' + id }, '← Tournament page')),
    el('div', { className: 'title-row' }, el('h2', {}, 'Manage: ' + t.name), registrationButton),
    el('p', {}, badge(t.sport, 'sport'), ' ', badge(STATUS_LABEL[t.status], t.status)),
    gamesBox,
    card(el('h3', {}, 'Bracket'), bracketView(t.bracket)),
    seedBox,
    card(el('h3', {}, 'Team entries'),
      t.teams.length ? el('div', { className: 'table-scroll' }, table(['Team', 'Captain', 'Players', 'Status', ''], teamRows))
                     : emptyNote('No teams have registered yet.')));
};

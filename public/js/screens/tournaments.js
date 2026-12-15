// Browse tournaments, and one tournament's page (details, register a team, live bracket)

Screens.tournaments = async function () {
  const sportId = new URLSearchParams(location.hash.split('?')[1]).get('sport') || '';
  const [sports, tournaments] = await Promise.all([
    api('/api/sports'),
    api('/api/tournaments' + (sportId ? '?sport_id=' + sportId : '')),
  ]);

  const filters = el('div', { className: 'chips' },
    el('a', { className: 'chip' + (sportId ? '' : ' active'), href: '#/tournaments' }, 'All sports'),
    sports.map(s => el('a', { className: 'chip' + (String(s.id) === sportId ? ' active' : ''),
                             href: '#/tournaments?sport=' + s.id }, s.name)));

  const list = tournaments.length
    ? el('div', { className: 'grid' }, tournaments.map(t =>
        el('article', { className: 'card tournament-card' },
          el('div', { className: 'card-top' }, badge(t.sport, 'sport'), badge(STATUS_LABEL[t.status], t.status)),
          el('h3', {}, el('a', { href: '#/t/' + t.id }, t.name)),
          el('p', { className: 'muted' }, t.location || ''),
          el('p', {}, `${t.approved_teams} / ${t.bracket_size} teams approved`),
          t.my_team_id ? el('p', { className: 'mine' }, 'You have a team here') : null,
          (t.games || []).map(game => el('section', { className: 'stack' },
            el('h4', {}, game.team1 + ' vs ' + game.team2), liveGameControls(game))))))
    : emptyNote('No tournaments yet.');

  return el('div', {}, el('h2', {}, 'Tournaments'), filters, list);
};

Screens.tournament = async function ({ id }, keepAlive) {
  const t = await api('/api/tournaments/' + id);

  // --- register a team / your team ---
  let teamBox;
  if (t.my_team) {
    teamBox = card(el('h3', {}, 'Your team'),
      el('p', {}, el('a', { href: '#/team/' + t.my_team.id }, t.my_team.name), ' ', badge(t.my_team.status)));
  } else if (t.status === 'open') {
    const nameInput = el('input', { placeholder: 'Team name', maxlength: 40, required: true });
    teamBox = card(el('h3', {}, 'Register a team'),
      el('p', { className: 'muted' }, `You'll be the captain. Your roster needs ${t.min_roster}–${t.max_roster} players, including you. You can invite teammates or reserve spots for them after creating the team.`),
      el('form', { className: 'inline-form', onsubmit: async e => {
        e.preventDefault();
        const team = await attempt(() => api(`/api/tournaments/${id}/teams`, 'POST', { name: nameInput.value }),
                                   'Team registered. Awaiting approval.');
        if (team) go('#/team/' + team.id);
      } }, nameInput, el('button', { className: 'primary' }, 'Register team')));
  } else {
    teamBox = card(el('p', { className: 'muted' }, 'Registration is closed for this tournament.'));
  }

  // --- live bracket: asks the server again every 5 seconds while this page is open ---
  const bracketHolder = el('div', {});
  let lastJson = '';
  async function refreshBracket() {
    try {
      const bracket = await api(`/api/tournaments/${id}/bracket`);
      const json = JSON.stringify(bracket);
      if (json !== lastJson) {  // only redraw when something changed
        lastJson = json;
        bracketHolder.replaceChildren(bracketView(bracket, t.my_team ? t.my_team.id : null));
      }
    } catch (_) { /* keep showing the last bracket if one request fails */ }
  }
  await refreshBracket();
  keepAlive(setInterval(refreshBracket, 5000));

  const teams = t.teams.length
    ? table(['Seed', 'Team', 'Captain', 'Players'], t.teams.map(team =>
        [team.seed ?? '—',
         t.my_team && team.id === t.my_team.id ? el('strong', { className: 'my-team-key' }, team.name + ' (your team)') : team.name,
         team.captain, team.players]))
    : emptyNote('No approved teams yet.');

  return el('div', {},
    el('p', {}, el('a', { href: '#/tournaments' }, '← All tournaments')),
    el('div', { className: 'title-row' },
      el('h2', {}, t.name),
      currentUser.is_admin ? el('a', { className: 'button', href: adminTournamentPath(t.id, 'teams') }, 'Manage tournament') : null),
    el('p', {}, badge(t.sport, 'sport'), ' ', badge(STATUS_LABEL[t.status], t.status)),
    el('p', { className: 'muted' },
      [t.location, `${t.bracket_size}-team single elimination`,
    ].filter(Boolean).join(' · ')),
    t.description ? el('p', {}, t.description) : null,
    teamBox,
    card(el('h3', {}, 'Bracket ', el('span', { className: 'live' }, '(updates automatically)')), bracketHolder),
    card(el('h3', {}, 'Teams'), teams));
};

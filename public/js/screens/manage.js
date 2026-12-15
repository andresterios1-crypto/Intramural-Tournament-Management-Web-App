// Competition controls inside the Admin tournament workspace.

function tournamentIsLocked(tournament) {
  return ['published', 'finished'].includes(tournament.status);
}

function adminEntries(tournament, teams) {
  const locked = tournamentIsLocked(tournament);
  const open = tournament.status === 'open';
  const registrationButton = locked ? null : el('button', {
    type: 'button', onclick: event => adminAction(event.currentTarget,
      () => api('/api/admin/tournaments/' + tournament.id + '/registration', 'POST', { open: !open }),
      open ? 'Registration closed' : 'Registration reopened'),
  }, open ? 'Close registration' : 'Reopen registration');
  return el('div', { className: 'admin-content-stack' },
    el('div', { className: 'admin-heading' }, el('h3', {}, 'Registered teams'), registrationButton),
    locked ? emptyNote('Team entries are locked while the bracket is published.') : null,
    adminTeamCards(teams, false, !locked));
}

function adminBracket(tournament) {
  const path = '/api/admin/tournaments/' + tournament.id;
  if (tournamentIsLocked(tournament)) {
    const canUnpublish = tournament.status === 'published' &&
      !tournament.games.some(game => !game.is_bye && game.winner_id);
    return adminPanel('Bracket', bracketView(tournament.bracket),
      canUnpublish ? el('button', { type: 'button', onclick: event => {
        if (confirm('Unpublish the bracket? This also removes the match schedule and pending score reports.'))
          adminAction(event.currentTarget, () => api(path + '/unpublish', 'POST'), 'Bracket unpublished');
      } }, 'Unpublish bracket') : null);
  }

  const order = tournament.teams.filter(team => team.status === 'approved');
  const needed = tournament.bracket_size / 2 + 1;
  const list = el('ol', { className: 'seed-list' });
  function move(index, delta) {
    const target = index + delta;
    [order[index], order[target]] = [order[target], order[index]];
    drawList();
    list.children[target]?.querySelector(delta < 0 ? '[data-seed-up]' : '[data-seed-down]')?.focus();
  }
  function drawList() {
    list.replaceChildren(...order.map((team, index) =>
      el('li', {}, el('span', {}, team.name),
        el('span', { className: 'actions' },
          el('button', { type: 'button', className: 'small', disabled: index === 0,
            'data-seed-up': true, 'aria-label': 'Move ' + team.name + ' up', onclick: () => move(index, -1) }, '↑'),
          el('button', { type: 'button', className: 'small', disabled: index === order.length - 1,
            'data-seed-down': true, 'aria-label': 'Move ' + team.name + ' down', onclick: () => move(index, 1) }, '↓')))));
  }
  drawList();
  return adminPanel('Seed and publish the bracket',
    emptyNote('Place seed 1 at the top. This bracket requires ' + needed + '–' + tournament.bracket_size + ' approved teams.'),
    order.length ? list : el('a', { href: adminTournamentPath(tournament.id, 'teams') }, 'Review team entries'),
    el('div', { className: 'actions' }, el('button', {
      type: 'button', className: 'primary', disabled: order.length < needed, onclick: event => {
        if (confirm('Publish this bracket and lock entries and rosters?')) {
          adminAction(event.currentTarget, () => api(path + '/publish', 'POST', { team_ids: order.map(team => team.id) }),
            'Bracket published');
        }
      },
    }, 'Publish bracket')));
}

function adminGameReports(game, path) {
  if (!game.reports.length) return emptyNote('No captain reports yet.');
  const disagree = game.reports.some(report =>
    report.score1 !== game.reports[0].score1 || report.score2 !== game.reports[0].score2);
  return el('div', { className: 'admin-game-reports' },
    el('h4', {}, 'Captain reports'),
    disagree ? el('p', { className: 'form-error' }, 'The reports disagree. Review both scores before confirming.') : null,
    el('ul', { className: 'admin-summary-list' }, game.reports.map(report =>
      el('li', { className: 'admin-summary-row' },
        el('div', {}, el('strong', {}, report.score1 + '–' + report.score2),
          el('span', { className: 'admin-subtle' }, report.team + ' · ' + report.reporter)),
        el('button', { type: 'button', className: 'admin-outline', onclick: event => {
          if (confirm('Confirm this report as the official result?')) {
            adminAction(event.currentTarget, () => api(path + '/reports/' + report.team_id + '/confirm',
              'POST', { revision: report.revision }), 'Official score confirmed');
          }
        } }, 'Confirm report')))));
}

function liveGameControls(game) {
  const path = '/api/admin/games/' + game.id;
  const context = scoreContext(game);
  const button = (label, endpoint, payload, disabled = false) => el('button', {
    type: 'button', disabled, onclick: event => {
      if (endpoint === '/score' && !confirm('Finalize this score and advance the winner?')) return;
      adminAction(event.currentTarget, () => api(path + endpoint, endpoint === '/score' ? 'PUT' : 'POST',
        { ...context, ...payload }), 'Scoreboard updated');
    },
  }, label);
  if (game.winner_id) return el('p', {}, 'Final · ' + game.score1 + '–' + game.score2);
  if (game.score1 == null) return button('Start game', '/start', {});
  return el('div', { className: 'stack' }, ['score1', 'score2'].map((side, index) =>
    el('div', { className: 'actions' }, el('strong', {}, (index ? game.team2 : game.team1) + ' ' + game[side]),
      button('−1', '/point', { side, delta: -1 }, game[side] === 0),
      button('+1', '/point', { side, delta: 1 }, game[side] >= 9999))),
    button('Finalize game', '/score', { score1: game.score1, score2: game.score2 }, game.score1 === game.score2));
}

function adminGameCard(game) {
  const path = '/api/admin/games/' + game.id;
  const ready = game.team1_id && game.team2_id;
  const schedule = adminForm([
    el('label', {}, 'Date and time', el('input', { name: 'start_time', type: 'datetime-local', value: game.start_time ?? '' })),
    el('label', {}, 'Location', el('input', { name: 'location', maxlength: 60, value: game.location ?? '' })),
  ], 'Save schedule', data => api(path, 'PUT', data), 'Schedule saved');
  const live = ready && !game.winner_id ? liveGameControls(game) : null;
  const score = ready ? adminForm(scoreFields(game, game), game.winner_id ? 'Correct final score' : 'Finish game', data =>
    api(path + '/score', 'PUT', scorePayload(game, data)), 'Official score saved') : null;
  const clear = game.winner_id ? el('button', { type: 'button', className: 'danger', onclick: event => {
    if (confirm('Clear this official result?')) {
      adminAction(event.currentTarget, () => api(path + '/score', 'DELETE', scoreContext(game)), 'Official score cleared');
    }
  } }, 'Clear official score') : null;
  return adminPanel((game.team1 || 'TBD') + ' vs ' + (game.team2 || 'TBD'),
    el('p', { className: 'admin-subtle' }, game.round_name),
    el('div', { className: 'admin-overview-grid' },
      el('div', {}, el('h4', {}, 'Schedule'), schedule),
      el('div', {}, el('h4', {}, game.winner_id ? 'Final score' : 'Live scoreboard'), live,
        score || emptyNote('Scores can be entered once both teams are set.'), clear)),
    ready && !game.winner_id ? adminGameReports(game, path) : null);
}

function adminGames(tournament) {
  if (!tournamentIsLocked(tournament)) {
    return adminPanel('Schedule & results', emptyNote('Publish the bracket to schedule games and review reports.'),
      el('a', { href: adminTournamentPath(tournament.id, 'bracket') }, 'Open bracket'));
  }
  const games = tournament.games.filter(game => !game.is_bye);
  return el('div', { className: 'admin-content-stack' }, games.length ? games.map(adminGameCard) :
    emptyNote('No games to schedule.'));
}

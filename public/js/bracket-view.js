// Draws a bracket: one column per round, one box per game.
// Used by the tournament page (players) and the manage page (organizers).
// myTeamId (optional): the viewer's team, highlighted so they can find their path through the bracket.

function bracketView(bracket, myTeamId = null) {
  if (!bracket.rounds.length) {
    return emptyNote('The bracket will appear here once the organizer publishes it.');
  }

  const columns = bracket.rounds.map(round =>
    el('div', { className: 'round' },
      el('h4', {}, round.name),
      el('div', { className: 'round-games' }, round.games.map(game => gameBox(game, myTeamId)))));

  const inBracket = myTeamId !== null && bracket.rounds.some(round =>
    round.games.some(game => game.team1_id === myTeamId || game.team2_id === myTeamId));

  return el('div', {},
    bracket.champion ? el('p', { className: 'champion' }, 'Champion: ' + bracket.champion) : null,
    inBracket ? el('p', { className: 'muted' }, el('span', { className: 'my-team-key' }, 'Your team'), ' is highlighted.') : null,
    el('div', { className: 'bracket' }, columns));
}

function gameBox(game, myTeamId = null) {
  const isMine = teamId => myTeamId !== null && teamId === myTeamId;
  const line = (teamId, name, score) => {
    const won = game.winner_id !== null && game.winner_id === teamId;
    const lost = game.winner_id !== null && teamId !== null && !won;
    return el('div', { className: 'line' + (won ? ' won' : '') + (lost ? ' lost' : '') + (isMine(teamId) ? ' my-team' : '') },
      el('span', {}, name || (game.is_bye && teamId === null ? 'Bye' : 'TBD')),
      el('span', { className: 'score' }, score ?? ''));
  };
  const mine = isMine(game.team1_id) || isMine(game.team2_id);
  return el('div', { className: 'game' + (game.winner_id ? ' done' : '') + (mine ? ' my-team' : '') },
    line(game.team1_id, game.team1, game.score1),
    line(game.team2_id, game.team2, game.score2),
    el('div', { className: 'game-meta' },
      game.is_bye ? 'Bye: advances automatically' : formatTime(game.start_time) + (game.location ? ' · ' + game.location : '')));
}

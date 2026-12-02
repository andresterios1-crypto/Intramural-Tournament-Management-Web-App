// Draws a bracket: one column per round, one box per game.
// Used by the tournament page (players) and the manage page (organizers).

function bracketView(bracket) {
  if (!bracket.rounds.length) {
    return emptyNote('The bracket will appear here once the organizer publishes it.');
  }

  const columns = bracket.rounds.map(round =>
    el('div', { className: 'round' },
      el('h4', {}, round.name),
      el('div', { className: 'round-games' }, round.games.map(gameBox))));

  return el('div', {},
    bracket.champion ? el('p', { className: 'champion' }, 'Champion: ' + bracket.champion) : null,
    el('div', { className: 'bracket' }, columns));
}

function gameBox(game) {
  const line = (teamId, name, score) => {
    const won = game.winner_id !== null && game.winner_id === teamId;
    const lost = game.winner_id !== null && teamId !== null && !won;
    return el('div', { className: 'line' + (won ? ' won' : '') + (lost ? ' lost' : '') },
      el('span', {}, name || (game.is_bye && teamId === null ? 'Bye' : 'TBD')),
      el('span', { className: 'score' }, score ?? ''));
  };
  return el('div', { className: 'game' + (game.winner_id ? ' done' : '') },
    line(game.team1_id, game.team1, game.score1),
    line(game.team2_id, game.team2, game.score2),
    el('div', { className: 'game-meta' },
      game.is_bye ? 'Bye: advances automatically' : formatTime(game.start_time) + (game.location ? ' · ' + game.location : '')));
}

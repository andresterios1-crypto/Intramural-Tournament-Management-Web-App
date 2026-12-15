// The team page (shared by captains and players), invite links, and "My Teams"

Screens.team = async function ({ id }) {
  const team = await api('/api/teams/' + id);
  const t = team.tournament;
  const redraw = () => go('#/team/' + id);

  // --- roster: the captain sees Remove buttons, a player sees Leave on their own row ---
  const canEdit = !team.roster_locked;
  const canInvite = canEdit && team.status !== 'rejected';
  const provisionalPath = '/api/teams/' + id + '/provisional';
  const rows = team.members.map(m => {
    let action = '';
    if (canEdit && team.is_captain && !m.is_captain) {
      action = el('button', { className: 'small danger', onclick: async () => {
        if (!confirm(`Remove ${m.name} from ${team.name}?`)) return;
        if (await attempt(() => api(`/api/teams/${id}/members/${m.id}`, 'DELETE'), `${m.name} removed`)) redraw();
      } }, 'Remove');
    } else if (canEdit && m.id === currentUser.id && !m.is_captain) {
      action = el('button', { className: 'small', onclick: async () => {
        if (!confirm(`Leave ${team.name}?`)) return;
        if (await attempt(() => api(`/api/teams/${id}/members/${m.id}`, 'DELETE'), 'You left the team')) go('#/my');
      } }, 'Leave team');
    }
    return [m.name + (m.id === currentUser.id ? ' (you)' : ''), m.is_captain ? badge('Captain', 'captain') : 'Player', action];
  });
  for (const player of team.provisional_players) {
    const playerPath = provisionalPath + '/' + player.id;
    const actions = [];
    if (team.is_captain && team.status !== 'rejected') {
      actions.push(el('button', { className: 'small', onclick: async event => {
        if (!confirm('Issue a new claim link? The previous link will stop working.')) return;
        const button = event.currentTarget;
        button.disabled = true;
        const result = await attempt(() => api(playerPath + '/link', 'POST'));
        button.disabled = false;
        if (result && button.isConnected) showClaimLink(player.name, result.claim_code);
      } }, 'New claim link'));
    }
    if (team.is_captain && canEdit) {
      actions.push(el('button', { className: 'small danger', onclick: async () => {
        if (!confirm(`Remove ${player.name} and cancel their claim link?`)) return;
        if (await attempt(() => api(playerPath, 'DELETE'), `${player.name} removed`)) redraw();
      } }, 'Remove'));
    }
    rows.push([player.name, badge('Provisional', 'pending'), el('div', { className: 'inline-form' }, actions)]);
  }

  function showClaimLink(name, code) {
    const link = `${location.origin}/#/claim/${code}`;
    const input = el('input', { value: link, readonly: true, onclick: () => input.select() });
    const copyStatus = el('p', { role: 'status', hidden: true });
    const dialog = el('dialog', { className: 'card claim-dialog', 'aria-labelledby': 'claim-link-title' },
      el('h3', { id: 'claim-link-title' }, `Claim link for ${name}`),
      el('p', {}, 'Share this link privately with the player. It expires in 7 days and can be used once.'),
      el('label', {}, 'Claim link', input),
      el('div', { className: 'inline-form' },
        el('button', { className: 'primary', onclick: async () => {
          try {
            await navigator.clipboard.writeText(link);
            copyStatus.textContent = 'Claim link copied.';
          } catch (_) {
            input.focus();
            input.select();
            copyStatus.textContent = 'Copy the selected link.';
          }
          copyStatus.hidden = false;
        } }, 'Copy claim link'),
        el('button', { onclick: () => dialog.close() }, 'Done')),
      copyStatus);
    dialog.addEventListener('close', () => {
      dialog.remove();
      redraw();
    }, { once: true });
    document.getElementById('screen').append(dialog);
    dialog.showModal();
  }

  let provisionalForm = null;
  if (team.is_captain && canInvite && team.roster_size < t.max_roster) {
    const submit = el('button', { type: 'submit', className: 'primary' }, 'Add provisional player');
    provisionalForm = el('form', { className: 'stack', onsubmit: async event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(provisionalForm));
      submit.disabled = true;
      const result = await attempt(() => api(provisionalPath, 'POST', data));
      submit.disabled = false;
      if (result && provisionalForm.isConnected) showClaimLink(data.name.trim(), result.claim_code);
    } },
      el('h4', {}, 'Add a provisional player'),
      el('p', { className: 'muted' }, 'Reserve a roster spot and give the player a link to set up their login.'),
      el('label', {}, "Player's name", el('input', { name: 'name', required: true, maxlength: 60 })),
      el('label', {}, 'Suggested username (optional)',
        el('input', { name: 'username', maxlength: 30, pattern: '[A-Za-z0-9_]{3,30}' })),
      submit);
  }

  // --- captain only: invite link ---
  let captainBox = null;
  if (team.is_captain) {
    const link = `${location.origin}/#/invite/${team.invite_code}`;
    captainBox = card(
      el('h3', {}, 'Invite team members'),
      canInvite
        ? el('div', {},
            el('p', { className: 'muted' }, 'Send this link to teammates. They sign in, accept, and join your roster.'),
            el('div', { className: 'inline-form' },
              el('input', { value: link, readonly: true, onclick: e => e.target.select() }),
              el('button', { className: 'primary', onclick: () =>
                navigator.clipboard.writeText(link).then(() => toast('Invite link copied')) }, 'Copy link'),
              el('button', { onclick: async () => {
                if (!confirm('Make a new link? The old link will stop working.')) return;
                if (await attempt(() => api(`/api/teams/${id}/invite/reset`, 'POST'), 'New invite link made')) redraw();
              } }, 'New link')))
        : el('p', { className: 'muted' }, team.roster_locked
          ? 'Rosters are locked because the bracket is published.'
          : 'This team was not accepted into the tournament.'));
  }

  const games = team.games.length
    ? el('div', { className: 'team-games' }, team.games.map(game => teamGameCard(team, game, redraw)))
    : emptyNote('Games show up here after the bracket is published.');

  const viewerNote = team.is_captain ? 'You are the captain of this team.'
    : team.is_member ? 'You are a player on this team.' : 'You are viewing this team.';

  return el('div', {},
    el('p', {}, currentUser.captain_view ? el('a', { href: '#/my' }, '← My Teams') : el('a', { href: '#/t/' + t.id }, '← ' + t.name)),
    el('div', { className: 'title-row' }, el('h2', {}, team.name), badge(team.status)),
    el('p', { className: 'muted' }, `${t.sport} · ${team.roster_size}/${t.max_roster} roster spots` +
      (team.provisional_count ? ` · ${team.provisional_count} provisional` : '') +
      (team.status === 'pending' ? ` · needs ${t.min_roster}+ players to be approved` : '') +
      (team.seed ? ` · Seed #${team.seed}` : '')),
    el('p', { className: 'viewer-note' }, viewerNote),
    captainBox,
    team.roster_visible ? card(el('h3', {}, 'Roster'), table(['Name', 'Role', ''], rows), provisionalForm) : null,
    card(el('h3', {}, 'Games'), games));
};

function teamGameCard(team, game, redraw) {
  const home = game.team1_id === team.id;
  const opponent = (home ? game.team2 : game.team1) || 'TBD';
  const report = team.score_reports.find(item => item.game_id === game.id);
  let result = null;
  if (game.winner_id) {
    const us = home ? game.score1 : game.score2;
    const them = home ? game.score2 : game.score1;
    result = el('strong', { className: game.winner_id === team.id ? 'win' : 'loss' },
      (game.winner_id === team.id ? 'Won ' : 'Lost ') + us + '–' + them);
  } else if (report) {
    const us = home ? report.score1 : report.score2;
    const them = home ? report.score2 : report.score1;
    result = badge(us + '–' + them + ' reported · Awaiting confirmation', 'pending');
  }

  let reportForm = null;
  if (team.is_captain && team.tournament.status === 'published' && !game.winner_id && game.team1_id && game.team2_id) {
    const submit = el('button', { type: 'submit', className: 'primary' }, 'Submit report');
    const feedback = el('p', { className: 'form-error', role: 'alert', hidden: true });
    const form = el('form', { className: 'stack', onsubmit: async event => {
      event.preventDefault();
      submit.disabled = true;
      feedback.hidden = true;
      const data = Object.fromEntries(new FormData(form));
      try {
        const path = '/api/teams/' + team.id + '/games/' + game.id + '/report';
        await api(path, 'PUT', scorePayload(game, data));
        if (form.isConnected) {
          toast('Score reported for admin confirmation');
          redraw();
        }
      } catch (error) {
        feedback.textContent = error.message;
        feedback.hidden = false;
      } finally {
        submit.disabled = false;
      }
    } }, scoreFields(game, report), feedback, el('div', { className: 'actions' }, submit));
    reportForm = el('details', { className: 'team-score-report' },
      el('summary', {}, report ? 'Update score report' : 'Report score'), form);
  }

  return el('article', { className: 'game-card' },
    el('div', { className: 'title-row' },
      el('h4', {}, 'vs ' + opponent), result),
    el('p', { className: 'game-card-meta muted' },
      [game.round_name, formatTime(game.start_time), game.location].filter(Boolean).join(' · ')),
    reportForm);
}

Screens.invite = async function ({ code }) {
  const invite = await api('/api/invites/' + encodeURIComponent(code));
  const accept = async () => {
    const result = await attempt(() => api(`/api/invites/${encodeURIComponent(code)}/accept`, 'POST'),
                                 `You joined ${invite.name}!`);
    if (result) go('#/team/' + result.team_id);
  };
  return el('div', { className: 'narrow' }, card(
    el('h2', {}, `Join ${invite.name}`),
    el('p', {}, `${invite.sport} · ${invite.tournament}`),
    el('p', { className: 'muted' }, `Captain: ${invite.captain} · ${invite.players}/${invite.max_roster} players`),
    invite.already_member
      ? el('p', {}, "You're already on this team. ", el('a', { href: '#/team/' + invite.id }, 'Go to team page'))
      : invite.accept_error ? emptyNote(invite.accept_error)
        : el('button', { className: 'primary wide', onclick: accept }, 'Accept invite')));
};

Screens.my = async function () {
  const [teams, games] = await Promise.all([
    api('/api/my/teams'), api('/api/my/games'),
  ]);

  const teamList = teams.length
    ? table(['Team', 'Tournament', 'Your role', 'Status', ''], teams.map(t => [
        el('a', { href: '#/team/' + t.id }, t.name), `${t.tournament} (${t.sport})`,
        t.is_captain ? badge('Captain', 'captain') : 'Player', badge(t.status),
        t.is_captain && t.status !== 'rejected' && ['open', 'closed'].includes(t.tournament_status)
          ? el('a', { href: '#/team/' + t.id }, 'Invite team members') : '']))
    : emptyNote("You're not on any teams yet. Find a tournament and register a team, or ask a captain for an invite link.");

  const upcoming = games.filter(g => !g.winner_id);
  const gameList = upcoming.length
    ? table(['When', 'Tournament', 'Round', 'Matchup', 'Where'], upcoming.map(g => [
        formatTime(g.start_time), g.tournament, g.round_name,
        `${g.team1 || 'TBD'} vs ${g.team2 || 'TBD'}`, g.location]))
    : emptyNote('No upcoming games.');

  return el('div', {},
    el('h2', {}, 'My Teams'),
    card(el('h3', {}, 'Teams'), teamList),
    card(el('h3', {}, 'Upcoming games'), gameList));
};

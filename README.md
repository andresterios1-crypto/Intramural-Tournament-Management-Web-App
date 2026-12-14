# IM Tournaments: Intramural Tournament Manager

CSE 108 final project. Students find intramural tournaments, register teams, invite teammates,
and follow live brackets. Organizers approve teams, publish brackets and record scores.

[Open the demo workspace](https://intramural-tournament-demo.pages.dev) · [Open the main site](https://intramural-tournament.pages.dev)

## Live demo accounts

| Persona | Username | Password | What to try |
|---|---|---|---|
| Demo admin | `admin` | Shared privately | Open **Admin → Users** to search, create, suspend, and reactivate demo accounts. |
| Tournament organizer | `organizer`, `organizer2` | `Password` | Open **My Teams** to manage the tournaments assigned to that account. |
| Team captain | `captain`, `captain2` | `Password` | Open a team you captain to manage its roster and copy invite links. |
| Player | `player`, `player2` | `Password` | Open **My Teams** to see your rosters, upcoming games, and results. |

The demo runs on its own Pages site, API Worker, and D1 database. It has one administrator.
Organizer and captain permissions apply to assigned tournaments and teams, so several accounts can hold those roles.

## Run it locally

```sh
uv sync --no-dev
uv run --no-dev python seed.py   # creates instance/intramural.db with demo data
uv run --no-dev python app.py    # http://localhost:8000
uv run --no-dev python -m unittest discover tests
```

To upgrade an existing local database, apply any pending SQL files in `migrations/` in order
with `sqlite3 instance/intramural.db < migrations/<file>.sql`.

Every demo password is `password`.

| Username | Who they are |
|---|---|
| `admin` | Admin: sports, tournaments, organizer assignments, users |
| `tgarcia` | Organizer of both tournaments |
| `alex` | Captain of Spike Squad (volleyball) **and** a regular player on Golden Boots (soccer) |
| `sam` | Captain of Golden Boots (soccer) |
| `pat` | On no teams: use them to accept an invite link |

## Demo script

1. **Live bracket:** open two browsers (one private window). Sign in as `alex` and open *Fall Volleyball Classic*.
   In the other, sign in as `tgarcia` → My Teams → Manage, then enter a semifinal score.
   Within 5 seconds the winner appears in the final in Alex's browser, without reloading.
2. **Captain vs player:** open *Golden Boots* as `sam` (captain tools, invite link, Remove buttons),
   then as `alex` (same page, player view).
3. **Invite:** copy Sam's invite link, open it signed out, sign in as `pat` and accept.
4. **Score fix:** after the final is played, try to change a semifinal winner. It's refused until the final is cleared.
5. **Provisional player:** as `sam`, add a player to the *Golden Boots* roster by name, with an optional
   suggested username. Open the private claim link while signed out and choose a password. The player
   occupies the same roster spot before and after claiming it.

## How it's built

| Part | Files |
|---|---|
| Tables | `migrations/` (users, sports, tournaments, teams, provisional players, and games) |
| Database access | `db.py`: the only file that talks to SQLite (`query()` and `batch()`) |
| Passwords | `security.py`: PBKDF2-SHA256, random salt per user, 100,000 iterations |
| Permissions | `permissions.py`: `is_captain`, `is_member`, `is_organizer`, `admin_required` |
| Bracket rules | `bracket.py`: seeding, byes, advancing winners, score corrections (no database code) |
| Routes | `app.py` (signup/login), `routes_teams.py`, `routes_organizer.py`, `routes_admin.py` |
| Front end | `public/index.html`, `public/js/screens/*.js` (one file per area), `public/style.css` |
| Tests | `tests/test_bracket.py`, `tests/test_api.py` |

**Permissions:** nobody has a fixed captain or organizer role. The server compares the signed-in user
with the team's `captain_user_id` or the tournament's organizers on every protected action.
The page uses the same answers (`is_captain`, `is_organizer`) only to decide which buttons to show.

### Bracket rules
- Brackets have 4 or 8 teams and need more than half filled (3–4 or 5–8 teams). Top seeds get the byes.
- Seeding pairs 1v4, 2v3 (4 teams) or 1v8, 4v5, 2v7, 3v6 (8 teams).
- Publishing creates every game and locks team entries and rosters.
- The server picks the winner from the score. Ties are refused (include overtime or penalties).
- Winner of (round, slot) goes to (round + 1, slot ÷ 2): team1 if the slot is even, team2 if odd.
- **Fixing a score:** if the winner changes and the next game is unplayed, the new winner replaces the old one.
  If the next game already has a result, the change is refused until that later result is cleared.

## Deploying to Cloudflare

Pages serves `public/` and forwards `/api/*` to the Flask Worker through a
service binding. The Worker uses the `DB` D1 binding for persistence. The
Pages project uses Direct Upload with `main` as the production branch.

With Node, Wrangler, and uv installed, run from the repository root:

```sh
wrangler d1 migrations apply DB --remote
uv run pywrangler deploy --env ""
```

Set the `SESSION_SECRET` Worker secret once, using a securely generated value.
Changing this secret will sign existing users out.

```sh
openssl rand -hex 32 | wrangler secret put SESSION_SECRET
```

Upload the frontend from the directory that contains the Pages configuration
and Functions:

```sh
cd pages
wrangler pages deploy ../public --project-name intramural-tournament --branch main --force
```

### Demo deployment

Run migrations and deploy the demo Worker from the repository root. Give the demo Worker its own
`SESSION_SECRET` with `wrangler secret put SESSION_SECRET --env demo`.

```sh
wrangler d1 migrations apply DB --env demo --remote
uv run pywrangler deploy --env demo
cd pages
wrangler pages deploy ../public --config wrangler.demo.toml --project-name intramural-tournament-demo --branch main --force
```

For a fresh demo database, generate a data-only import with
`uv run python demo_seed.py /tmp/intramural-demo-seed.sql` from the repository root and enter
the private admin password when prompted. Import the file with
`wrangler d1 execute DB --env demo --remote --file /tmp/intramural-demo-seed.sql`.

Use the local seed data for demos on your machine. For a fresh public deployment,
the first admin should create a personal account through the site. Verify their
username before promoting that user in D1.

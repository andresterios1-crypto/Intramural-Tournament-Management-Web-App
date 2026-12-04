# IM Tournaments: Intramural Tournament Manager

CSE 108 final project. Students find intramural tournaments, register teams, invite teammates,
and follow live brackets. Organizers approve teams, publish brackets and record scores.

## Run it locally

```sh
pip install -r requirements.txt
python seed.py          # creates instance/intramural.db with demo data (python seed.py --reset to start over)
python app.py           # http://localhost:8000
python -m unittest discover tests
```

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

## How it's built

| Part | Files |
|---|---|
| Tables | `migrations/0001_initial.sql` (user, sport, tournament, tournament_organizer, team, team_member, game) |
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

**Leaving a team:** a captain can't leave, but can hand the role to a teammate (*Make captain*) or withdraw
the whole team before the bracket is published. A rejected team never plays, so its players can leave it
(and its captain can withdraw it) at any time, which frees them to join another team in that tournament.

### Bracket rules
- Brackets have 4 or 8 teams and need more than half filled (3–4 or 5–8 teams). Top seeds get the byes.
- Seeding pairs 1v4, 2v3 (4 teams) or 1v8, 4v5, 2v7, 3v6 (8 teams).
- Publishing creates every game and locks team entries and rosters.
- The server picks the winner from the score. Ties are refused (include overtime or penalties).
- Winner of (round, slot) goes to (round + 1, slot ÷ 2): team1 if the slot is even, team2 if odd.
- **Fixing a score:** if the winner changes and the next game is unplayed, the new winner replaces the old one.
  If the next game already has a result, the change is refused until that later result is cleared.

## Deploying to Cloudflare (for Zach)

The app is written so only `db.py` has to change:

1. **`db.py`:** replace `query()` and `batch()` with D1 versions, like Lab 8's `src/worker.py` `query()`.
   Keep the same return shapes: rows as dicts, writes as `{"changes": meta.changes, "last_id": meta.last_row_id}`,
   and `batch()` → `DB.batch([...])`. Turn D1 constraint errors into `db.IntegrityError`.
2. **`security.py`:** the hash format matches Lab 8's worker exactly (`pbkdf2:sha256:100000$salt$hash`).
   If `hashlib.pbkdf2_hmac` is slow on Workers, swap in Lab 8's Web Crypto `password_hash()`.
   Existing hashes keep working either way.
3. **Entry point:** add `src/worker.py` with `from app import app` and `Default = wsgi.entrypoint(app)`.
   `public/` is already the assets folder. Sessions use Flask's signed cookie: set the `SESSION_SECRET` secret.
4. **Database:** `wrangler d1 execute <db> --remote --file=migrations/0001_initial.sql`, then
   `python seed.py --sql dev/seed.sql` and run that file once on the empty database.

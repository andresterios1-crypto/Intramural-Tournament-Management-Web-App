# IM Tournaments: Intramural Tournament Manager

CSE 108 final project. Students find intramural tournaments, register teams, invite teammates,
and follow live brackets. Captains report scores for their teams. The admin manages entries,
schedules games, publishes brackets, and confirms official results.

[Open the demo workspace](https://intramural-tournament-demo.pages.dev) · [Open the main site](https://intramural-tournament.pages.dev)

## Live demo accounts

On the demo site, **Create account** lets anyone choose Player, Captain, or Admin. Captains register a team in an open tournament. Each new admin manages the shared demo database. Production signup creates an ordinary account, which an existing admin can promote.

| Persona | Username | Password | What to try |
|---|---|---|---|
| Demo admin | `admin` | `CampusDemo-Admin-47!` | Open **Admin → Tournaments** to review entries, publish brackets, and confirm reports. Open **Admin → Users** to manage demo accounts. |
| Team captain | `captain`, `captain2` | `Password` | Open a team you captain to manage its roster and report scores for its games. |
| Player | `player`, `player2` | `Password` | Open **My Teams** to see your rosters, upcoming games, and results. |

These published credentials are for the isolated demo workspace, which has its own Pages site,
API Worker, and D1 database. Captain access is scoped to the team the account captains.

## Password hashing demo for CSE 108

The four captain and player accounts above share the login password `Password`.
Each account gets its own random 16-byte salt. The app derives a 256-bit password hash with
PBKDF2-SHA256 and 100,000 iterations. D1 stores the algorithm, iteration count, salt, and
digest together in `user.password_hash` using the format `pbkdf2:sha256:100000$<salt>$<digest>`.
At sign-in, the Flask Worker uses the stored salt to recompute the digest and checks it with
`hmac.compare_digest`. See [`security.py`](security.py) and [`app.py`](app.py).

### Show the stored values in Cloudflare

1. Open **intramural-tournament-demo** and select **Console**.
   [Cloudflare D1 dashboard](https://dash.cloudflare.com/?to=/:account/workers/d1)
2. Run the query below to see the four published accounts with their salts and digests
   in separate columns. [View definition](demo_password_proof.sql)

   ```sql
   SELECT username, algorithm, iterations, salt, digest
   FROM demo_password_proof
   ORDER BY username;
   ```

3. Compare `captain` and `player`. Both sign in with `Password`, and their salt and digest
   values are different. To show all four accounts at once, run this query. Each count should be `4`.

   ```sql
   SELECT COUNT(*) AS accounts,
          COUNT(DISTINCT salt) AS distinct_salts,
          COUNT(DISTINCT digest) AS distinct_digests
   FROM demo_password_proof;
   ```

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
| `admin` | Admin: sports, tournaments, brackets, official results, users |
| `alex` | Captain of Spike Squad (volleyball) **and** a regular player on Golden Boots (soccer) |
| `sam` | Captain of Golden Boots (soccer) |
| `pat` | On no teams: use them to accept an invite link |

## Demo script

1. **Score report:** sign in as `alex` and open *Spike Squad* to report a semifinal score under **Games**.
   In another browser, sign in as `admin`, select *Fall Volleyball Classic* in **Admin → Tournaments**,
   and confirm the report under **Schedule & results**. The tournament bracket advances after confirmation.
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
| Tables | `migrations/` (users, sports, tournaments, teams, provisional players, games, and score reports) |
| Database access | `db.py`: the only file that talks to SQLite (`query()` and `batch()`) |
| Passwords | `security.py`: PBKDF2-SHA256, random salt per user, 100,000 iterations |
| Permissions | `permissions.py`: `is_captain`, `is_member`, `admin_required` |
| Bracket rules | `bracket.py`: seeding, byes, advancing winners, score corrections (no database code) |
| Routes | `app.py` (signup/login), `routes_teams.py`, `routes_competition.py`, `routes_admin.py` |
| Front end | `public/index.html`, `public/js/screens/*.js` (one file per area), `public/style.css` |
| Tests | `tests/test_bracket.py`, `tests/test_api.py` |

**Permissions:** the API checks team membership for private rosters and captaincy for invites,
roster changes, and match reporting. The admin can transfer captaincy to an active teammate,
manage tournament operations, and save or confirm official results. A captain may also be a
regular player on a different team.

### Bracket rules
- Brackets have 4 or 8 teams and need more than half filled (3–4 or 5–8 teams). Top seeds get the byes.
- Seeding pairs 1v4, 2v3 (4 teams) or 1v8, 4v5, 2v7, 3v6 (8 teams).
- Publishing creates every game and locks team entries and rosters.
- A captain's report stays pending until the admin confirms it or saves an official score.
  The server advances the official winner. Ties are refused (include overtime or penalties).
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
cd pages/demo
wrangler pages deploy ../../public --project-name intramural-tournament-demo --branch main --force
```

For a fresh demo database, generate the import with
`uv run python demo_seed.py /tmp/intramural-demo-seed.sql` from the repository root.
Import the file with
`wrangler d1 execute DB --env demo --remote --file /tmp/intramural-demo-seed.sql`.
Install the class walkthrough view with
`wrangler d1 execute DB --env demo --remote --file demo_password_proof.sql`.

Use the local seed data for demos on your machine. For a fresh public deployment,
the first admin should create a personal account through the site. Verify their
username before promoting that user in D1.

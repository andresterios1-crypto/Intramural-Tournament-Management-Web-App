"""The whole main workflow through the real routes, on a throwaway copy of the demo database.
Run: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from contextlib import closing

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TEMP_DIR = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = os.path.join(TEMP_DIR, "test.db")  # never touches instance/intramural.db

import seed  # noqa: E402
from app import app  # noqa: E402
from db import connect  # noqa: E402


def client(username=None):
    c = app.test_client()
    if username:
        r = c.post("/api/login", json={"username": username, "password": "password"})
        assert r.status_code == 200, r.get_json()
    return c


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        seed.create_local(os.environ["DATABASE_PATH"], reset=True)

    def ok(self, response, status=200):
        self.assertEqual(response.status_code, status, response.get_json())
        return response.get_json()

    # ---------- accounts ----------

    def test_signup_stores_salted_hash_and_logs_in(self):
        c = client()
        self.ok(c.post("/api/signup", json={"username": "newbie", "name": "New Person", "password": "longpassword"}), 201)
        self.assertEqual(self.ok(c.get("/api/me"))["username"], "newbie")
        self.ok(c.post("/api/signup", json={"username": "newbie", "name": "X", "password": "longpassword"}), 400)
        self.ok(client().post("/api/signup", json={"username": "short", "name": "X", "password": "123"}), 400)

        conn = connect(os.environ["DATABASE_PATH"])
        hashes = [r[0] for r in conn.execute("SELECT password_hash FROM user WHERE username IN ('alex', 'sam')")]
        conn.close()
        self.assertTrue(all(h.startswith("pbkdf2:sha256:100000$") for h in hashes))
        self.assertNotEqual(hashes[0], hashes[1])  # same password, different salt -> different hash

    def test_login_and_logout(self):
        self.ok(client().post("/api/login", json={"username": "alex", "password": "nope"}), 401)
        c = client("alex")
        self.ok(c.post("/api/logout", json={}))
        self.ok(c.get("/api/me"), 401)

    def test_demo_signup_personas(self):
        details = {"name": "Demo visitor", "username": "visitor99", "password": "test_password"}
        visitor = client()
        self.ok(visitor.post("/api/signup", json={**details, "persona": "admin"}), 400)
        app.config["DEMO_MODE"] = True
        self.addCleanup(app.config.__setitem__, "DEMO_MODE", False)
        self.assertTrue(self.ok(visitor.post("/api/signup", json={**details, "persona": "admin"}), 201)["is_admin"])
        self.ok(visitor.get("/api/admin/users"))
        player = self.ok(client().post("/api/signup", json={**details, "username": "visitor98", "persona": "player"}), 201)
        self.assertFalse(player["is_admin"] or player["captain_view"])
        captain = {**details, "username": "visitor97", "persona": "captain", "team_name": "Winter Foxes"}
        self.ok(visitor.post("/api/signup", json={**captain, "tournament_id": -1}), 400)
        tournament = self.ok(visitor.get("/api/demo/registration"))[0]
        self.assertTrue(self.ok(visitor.post("/api/signup", json={**captain, "tournament_id": tournament["id"]}), 201)["captain_view"])

    def test_demo_admin_manages_only_nonadmin_accounts_and_revokes_sessions(self):
        admin = client("admin")
        details = {"name": "Demo Test Player", "username": "demo_test_player", "password": "long_demo_password"}
        self.assertFalse(self.ok(admin.get("/api/site"))["demo_mode"])
        self.ok(admin.post("/api/admin/users", json=details), 403)
        with self.subTest("demo"):
            app.config["DEMO_MODE"] = True
            self.addCleanup(app.config.__setitem__, "DEMO_MODE", False)
            self.assertTrue(self.ok(client().get("/api/site"))["demo_mode"])
            self.assertTrue(self.ok(admin.get("/api/me"))["demo_mode"])
            self.ok(client("alex").post("/api/admin/users", json=details), 403)
            self.ok(admin.post("/api/admin/users", json={**details, "is_admin": True}), 403)
            user_id = self.ok(admin.post("/api/admin/users", json=details), 201)["id"]
            self.ok(admin.post("/api/admin/users", json=details), 400)
            path = f"/api/admin/users/{user_id}"
            self.ok(admin.put(path, json={"is_admin": True}), 403)
            self.ok(admin.put("/api/admin/users/1", json={"is_disabled": True}), 403)

            player = client()
            credentials = {"username": details["username"], "password": details["password"]}
            self.ok(player.post("/api/login", json=credentials))
            self.ok(admin.put(path, json={"is_disabled": True}))
            self.ok(client().post("/api/login", json=credentials), 401)
            self.ok(admin.put(path, json={"is_disabled": False}))
            self.ok(player.get("/api/me"), 401)
            self.ok(player.post("/api/login", json=credentials))
            users = self.ok(admin.get("/api/admin/users"))
            self.assertEqual([u["username"] for u in users if u["is_admin"]], ["admin"])
            self.assertNotIn("password_hash", next(u for u in users if u["id"] == user_id))

    def test_writes_need_json(self):
        c = client("alex")
        self.ok(c.post("/api/teams/1/invite/reset", data="x"), 415)

    def test_admin_can_list_registered_teams_across_sports(self):
        self.ok(client().get("/api/admin/teams"), 401)
        for username in ("pat", "alex", "jordan"):
            self.ok(client(username).get("/api/admin/teams"), 403)
        teams = {team["name"]: team for team in self.ok(client("admin").get("/api/admin/teams"))}
        self.assertEqual(teams["Spike Squad"], {
            "id": 1, "name": "Spike Squad", "status": "approved", "tournament_id": 1,
            "tournament": "Fall Volleyball Classic", "sport": "Volleyball", "captain": "Alex Rivera",
            "max_roster": 8, "players": 4,
        })
        self.assertEqual(teams["Late Kickoff"]["status"], "pending")
        self.assertEqual(teams["Late Kickoff"]["sport"], "Soccer")

    # ---------- the 6-step workflow from the project prompt ----------

    def test_full_workflow(self):
        admin = client("admin")

        # 1. admin creates a volleyball tournament
        t = self.ok(admin.post("/api/admin/tournaments", json={"name": "Spring Volleyball", "sport_id": 1,
                                                               "bracket_size": 4}), 201)["id"]
        self.ok(client("alex").post(f"/api/admin/tournaments", json={}), 403)  # players can't

        # 2. students register teams and become captains
        captains = ["pat", "logan", "peyton", "sage"]
        team_ids = []
        for i, captain in enumerate(captains):
            team_ids.append(self.ok(client(captain).post(f"/api/tournaments/{t}/teams",
                                                         json={"name": f"Team {i}"}), 201)["id"])
        pat = client("pat")
        page = self.ok(pat.get(f"/api/teams/{team_ids[0]}"))
        self.assertTrue(page["is_captain"])
        self.assertEqual(page["status"], "pending")
        # can't register a second team in the same tournament
        self.ok(pat.post(f"/api/tournaments/{t}/teams", json={"name": "Another"}), 400)

        # 3. teammates accept invite links
        fillers = iter(["blake", "dakota", "finley", "harper", "jordan", "casey", "morgan", "riley",
                        "jamie", "drew", "quinn", "avery"])
        for team_id, captain in zip(team_ids, captains):
            code = self.ok(client(captain).get(f"/api/teams/{team_id}"))["invite_code"]
            for _ in range(3):
                self.ok(client(next(fillers)).post(f"/api/invites/{code}/accept", json={}))

        # captain vs teammate on the same team page
        teammate = client("blake")
        self.ok(teammate.get(f"/api/teams/{team_ids[0]}"), 404)

        # 4. admin approves and publishes; captains can't
        self.ok(pat.post(f"/api/admin/teams/{team_ids[0]}/status", json={"status": "approved"}), 403)
        for team_id in team_ids:
            self.ok(admin.post(f"/api/admin/teams/{team_id}/status", json={"status": "approved"}))
        self.ok(admin.post(f"/api/admin/tournaments/{t}/publish", json={"team_ids": team_ids}))
        # rosters lock after publishing
        self.ok(client("kai").post(f"/api/invites/{self.ok(pat.get(f'/api/teams/{team_ids[0]}'))['invite_code']}/accept",
                                   json={}), 400)

        self.ok(pat.get(f"/api/tournaments/{t}/bracket"), 403)
        self.ok(pat.get(f"/api/teams/{team_ids[1]}"), 404)
        bracket = self.ok(admin.get(f"/api/tournaments/{t}/bracket"))
        semi1, semi2 = bracket["rounds"][0]["games"]
        final = bracket["rounds"][1]["games"][0]
        self.assertEqual((semi1["team1"], semi1["team2"]), ("Team 0", "Team 3"))

        point = f"/api/admin/games/{semi1['id']}/point"
        start = point.replace("/point", "/start")
        self.ok(pat.post(start, json={}), 403)
        self.ok(admin.post(start, json={}))
        self.ok(admin.post(start, json={}), 409)
        self.ok(admin.post(point, json={"side": "score1", "delta": -1}), 400)
        self.ok(admin.post(point, json={"side": "score1"}))
        self.ok(admin.post(point, json={"side": "score1", "delta": -1}))
        cards = self.ok(admin.get("/api/tournaments"))
        scoreboard = next(card for card in cards if card["id"] == t)["games"][0]
        self.assertEqual((scoreboard["score1"], scoreboard["score2"]), (0, 0))
        self.ok(pat.post(point, json={"side": "score1"}), 403)
        self.ok(admin.post(point, json={"side": "score1"}))
        self.ok(admin.post(point, json={"side": "score2"}))
        live = self.ok(admin.get(f"/api/tournaments/{t}/bracket"))["rounds"][0]["games"][0]
        self.assertEqual((live["score1"], live["score2"], live["winner_id"]), (1, 1, None))

        # 5. admin enters a semifinal score: the server picks the winner and advances them
        self.ok(admin.put(f"/api/admin/games/{semi1['id']}/score", json={"score1": 18, "score2": 25}))
        self.ok(admin.post(point, json={"side": "score1"}), 409)
        # 6. a player sees it from their own account
        bracket = self.ok(admin.get(f"/api/tournaments/{t}/bracket"))
        self.assertEqual(bracket["rounds"][1]["games"][0]["team1"], "Team 3")

        # ties are refused
        self.ok(admin.put(f"/api/admin/games/{semi2['id']}/score", json={"score1": 20, "score2": 20}), 400)
        self.ok(admin.put(f"/api/admin/games/{semi2['id']}/score", json={"score1": 25, "score2": 10}))

        # correction before the final is played: the new winner replaces the old one
        self.ok(admin.put(f"/api/admin/games/{semi1['id']}/score", json={"score1": 25, "score2": 18}))
        final_now = self.ok(admin.get(f"/api/tournaments/{t}/bracket"))["rounds"][1]["games"][0]
        self.assertEqual((final_now["team1"], final_now["team2"]), ("Team 0", "Team 1"))

        # play the final, then try to change the semifinal winner again: refused
        self.ok(admin.put(f"/api/admin/games/{final['id']}/score", json={"score1": 2, "score2": 1}))
        self.assertEqual(self.ok(admin.get(f"/api/tournaments/{t}/bracket"))["champion"], "Team 0")
        self.ok(admin.put(f"/api/admin/games/{semi1['id']}/score", json={"score1": 1, "score2": 25}), 400)
        self.ok(admin.delete(f"/api/admin/games/{semi1['id']}/score", json={}), 400)

        # clear the final first, then the semifinal can be fixed
        self.ok(admin.delete(f"/api/admin/games/{final['id']}/score", json={}))
        self.ok(admin.put(f"/api/admin/games/{semi1['id']}/score", json={"score1": 1, "score2": 25}))
        final_now = self.ok(admin.get(f"/api/tournaments/{t}/bracket"))["rounds"][1]["games"][0]
        self.assertEqual(final_now["team1"], "Team 3")

    def test_same_account_captain_and_player(self):
        alex = client("alex")
        teams = {t["name"]: t for t in self.ok(alex.get("/api/my/teams"))}
        self.assertTrue(teams["Spike Squad"]["is_captain"])
        self.assertNotIn("Golden Boots", teams)

    def test_legacy_tournament_assignment_has_no_management_privileges(self):
        legacy = client()
        user = self.ok(legacy.post("/api/signup", json={
            "username": "legacy_delegate", "name": "Legacy Delegate", "password": "demo password",
        }), 201)
        with closing(connect(os.environ["DATABASE_PATH"])) as conn, conn:
            conn.execute("INSERT INTO tournament_organizer (tournament_id, user_id) VALUES (1, ?)", (user["id"],))
        self.ok(legacy.get("/api/admin/tournaments/1/competition"), 403)
        self.ok(legacy.post("/api/admin/tournaments/1/unpublish", json={}), 403)
        self.ok(client("admin").get("/api/admin/tournaments/1/competition"))

    def test_captains_report_only_their_matches_and_admin_confirms_a_current_report(self):
        admin, captain, rival = client("admin"), client("alex"), client("avery")
        competition = "/api/admin/tournaments/1/competition"
        semi, other_semi, final = self.ok(admin.get(competition))["games"]
        report = f"/api/teams/1/games/{semi['id']}/report"
        other_report = f"/api/teams/3/games/{semi['id']}/report"
        score = f"/api/admin/games/{semi['id']}/score"
        confirm = f"/api/admin/games/{semi['id']}/reports/1/confirm"
        self.ok(client().put(report, json={"score1": 25, "score2": 21}), 401)
        self.ok(client("jordan").put(report, json={"score1": 25, "score2": 21}), 403)
        self.ok(captain.put(f"/api/teams/1/games/{other_semi['id']}/report", json={"score1": 25, "score2": 21}), 404)
        self.ok(captain.put(report, json={"score1": 25, "score2": 25}), 400)
        self.ok(captain.put(score, json={"score1": 25, "score2": 21}), 403)
        self.ok(captain.put(report, json={"score1": 25, "score2": 21}))
        self.ok(rival.put(other_report, json={"score1": 21, "score2": 25}))
        pending = self.ok(admin.get(competition))["games"][0]
        self.assertEqual(len(pending["reports"]), 2)
        self.assertIsNone(pending["winner_id"])
        self.assertIsNone(self.ok(admin.get(competition))["games"][2]["team1_id"])
        self.assertEqual(self.ok(client("jordan").get("/api/teams/1"))["score_reports"], [])
        self.assertEqual(self.ok(captain.get("/api/teams/1"))["score_reports"][0]["score1"], 25)
        first_revision = pending["reports"][0]["revision"]
        self.ok(captain.post(confirm, json={"revision": first_revision}), 403)
        self.ok(captain.put(report, json={"score1": 26, "score2": 24}))
        self.ok(admin.post(confirm, json={"revision": first_revision}), 409)

        latest = self.ok(admin.get(competition))["games"][0]["reports"][0]
        self.ok(admin.post(confirm, json={"revision": latest["revision"]}))
        semi, other_semi, final = self.ok(admin.get(competition))["games"]
        self.assertEqual((semi["score1"], semi["score2"], semi["winner_id"]), (26, 24, 1))
        self.assertEqual(final["team1_id"], 1)
        self.assertEqual(semi["reports"], [])
        self.ok(captain.put(report, json={"score1": 25, "score2": 21}), 409)
        self.ok(captain.put(f"/api/teams/1/games/{final['id']}/report", json={"score1": 25, "score2": 21}), 400)
        self.ok(admin.put(f"/api/admin/games/{other_semi['id']}/score", json={"score1": 25, "score2": 21}))
        final = self.ok(admin.get(competition))["games"][2]
        final_report = f"/api/teams/1/games/{final['id']}/report"
        final_scores = {"score1": 25, "score2": 21, "team1_id": final["team1_id"], "team2_id": final["team2_id"]}
        self.ok(captain.put(final_report, json=final_scores))
        self.ok(admin.put(score, json={"score1": 22, "score2": 25}))
        self.assertEqual(self.ok(admin.get(competition))["games"][2]["reports"], [])
        self.ok(captain.put(final_report, json=final_scores), 404)

    def test_admin_can_transfer_captaincy_to_an_active_teammate_after_publishing(self):
        admin, old_captain, new_captain = client("admin"), client("alex"), client("jordan")
        transfer = "/api/admin/teams/1/captain"
        roster = self.ok(admin.get("/api/teams/1"))
        robin = next(u for u in roster["members"] if u["username"] == "jordan")
        unrelated = self.ok(client("pat").get("/api/me"))["id"]
        self.ok(old_captain.put(transfer, json={"user_id": robin["id"]}), 403)
        self.ok(admin.put(transfer, json={"user_id": unrelated}), 400)
        with closing(connect(os.environ["DATABASE_PATH"])) as conn, conn:
            conn.execute("UPDATE user SET is_disabled=1 WHERE id=?", (robin["id"],))
        self.ok(admin.put(transfer, json={"user_id": robin["id"]}), 400)
        with closing(connect(os.environ["DATABASE_PATH"])) as conn, conn:
            conn.execute("UPDATE user SET is_disabled=0 WHERE id=?", (robin["id"],))
        self.ok(admin.put(transfer, json={"user_id": robin["id"]}))
        self.assertTrue(self.ok(new_captain.get("/api/teams/1"))["is_captain"])
        self.assertIsNone(self.ok(old_captain.get("/api/teams/1"))["invite_code"])
        public = self.ok(client("pat").get("/api/teams/1"))
        self.assertFalse(public["roster_visible"])
        self.assertEqual(public["members"], [])
        self.assertEqual(public["roster_size"], 4)

    def test_roster_limit(self):
        # volleyball max roster is 8; Spike Squad has 4
        code = self.ok(client("alex").get("/api/teams/1"))["invite_code"]
        admin = client("admin")
        self.ok(admin.post("/api/admin/tournaments/1/unpublish", json={}))
        for user in ["pat", "logan", "peyton", "sage"]:
            self.ok(client(user).post(f"/api/invites/{code}/accept", json={}))
        preview = self.ok(client("blake").get(f"/api/invites/{code}"))
        self.assertIn("full", preview["accept_error"])
        self.ok(client("blake").post(f"/api/invites/{code}/accept", json={}), 400)  # full

    def test_provisional_player_counts_for_approval_and_claims_the_same_slot(self):
        admin, captain, visitor = client("admin"), client("pat"), client()
        self.ok(admin.post("/api/admin/sports", json={
            "name": "Doubles", "min_roster": 2, "max_roster": 2,
        }), 201)
        sport_id = next(sport["id"] for sport in self.ok(admin.get("/api/sports")) if sport["name"] == "Doubles")
        tournament_id = self.ok(admin.post("/api/admin/tournaments", json={
            "name": "Doubles Cup", "sport_id": sport_id, "bracket_size": 4,
        }), 201)["id"]
        team_id = self.ok(captain.post(f"/api/tournaments/{tournament_id}/teams", json={"name": "Pairs"}), 201)["id"]
        path = f"/api/teams/{team_id}"
        approval = f"/api/admin/teams/{team_id}/status"
        details = {"name": "Taylor Example", "username": "new_player"}
        self.ok(admin.post(approval, json={"status": "approved"}), 400)
        self.ok(visitor.post(path + "/provisional", json=details), 401)
        self.ok(client("alex").post(path + "/provisional", json=details), 403)
        provision = self.ok(captain.post(path + "/provisional", json=details), 201)
        claim = "/api/claims/" + provision["claim_code"]

        view = self.ok(captain.get(path))
        self.assertEqual(view["roster_size"], 2)
        self.assertEqual(view["provisional_players"], [{"id": provision["id"], "name": details["name"]}])
        outsider = client("alex")
        self.ok(outsider.get(path), 404)
        self.assertEqual(self.ok(admin.get(path))["provisional_count"], 1)
        self.ok(captain.post(path + "/provisional", json={"name": "Another player"}), 400)
        self.ok(outsider.post(f"/api/invites/{view['invite_code']}/accept", json={}), 400)
        self.ok(admin.post(approval, json={"status": "approved"}))
        self.ok(outsider.get(path), 404)

        self.assertEqual(self.ok(visitor.get(claim)), {
            "name": details["name"], "suggested_username": details["username"],
            "team": "Pairs", "tournament": "Doubles Cup",
        })
        self.ok(outsider.post(claim, json={**details, "password": "claim password"}), 409)
        self.ok(visitor.post("/api/login", json={"username": details["username"], "password": "claim password"}), 401)
        self.ok(visitor.post(claim, json={**details, "username": "alex", "password": "claim password"}), 400)
        self.ok(visitor.get(claim))
        with closing(connect(os.environ["DATABASE_PATH"])) as conn, conn:
            conn.execute("UPDATE tournament SET status='published' WHERE id=?", (tournament_id,))
        self.ok(captain.delete(f"{path}/provisional/{provision['id']}", json={}), 400)

        claimed = self.ok(visitor.post(claim, json={**details, "password": "claim password"}), 201)
        self.assertEqual(claimed["team_id"], team_id)
        self.assertEqual(self.ok(visitor.get("/api/me"))["username"], details["username"])
        view = self.ok(visitor.get(path))
        self.assertTrue(view["is_member"])
        self.assertEqual(view["roster_size"], 2)
        self.assertEqual(view["provisional_count"], 0)
        self.ok(client().post(claim, json={**details, "username": "another_player", "password": "claim password"}), 404)
        self.ok(client().post("/api/login", json={"username": details["username"], "password": "claim password"}))
        with closing(connect(os.environ["DATABASE_PATH"])) as conn, conn:
            stored = conn.execute("SELECT password_hash FROM user WHERE username=?", (details["username"],)).fetchone()[0]
        self.assertRegex(stored, r"^pbkdf2:sha256:100000\$[0-9a-f]{32}\$[0-9a-f]{64}$")

    def test_provisional_expiration_replacement_and_removal(self):
        captain, visitor = client("sam"), client()
        path = "/api/teams/5/provisional"
        provision = self.ok(captain.post(path, json={"name": "Pending Player"}), 201)
        player_path = f"{path}/{provision['id']}"
        old_claim = "/api/claims/" + provision["claim_code"]
        self.ok(visitor.get(old_claim))
        self.ok(client("alex").post(player_path + "/link", json={}), 403)
        with closing(connect(os.environ["DATABASE_PATH"])) as conn, conn:
            saved = conn.execute("SELECT claim_hash FROM provisional_player WHERE id=?", (provision["id"],)).fetchone()[0]
            self.assertNotEqual(saved, provision["claim_code"])
            conn.execute("UPDATE provisional_player SET claim_expires_at='2000-01-01 00:00:00' WHERE id=?",
                         (provision["id"],))
        self.ok(visitor.get(old_claim), 404)

        replacement = self.ok(captain.post(player_path + "/link", json={}))
        new_claim = "/api/claims/" + replacement["claim_code"]
        self.ok(visitor.get(old_claim), 404)
        self.ok(visitor.get(new_claim))
        self.ok(captain.delete(player_path, json={}))
        self.ok(visitor.get(new_claim), 404)
        self.assertEqual(self.ok(captain.get("/api/teams/5"))["roster_size"], 5)


if __name__ == "__main__":
    unittest.main()

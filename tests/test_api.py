"""The whole main workflow through the real routes, on a throwaway copy of the demo database.
Run: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TEMP_DIR = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = os.path.join(TEMP_DIR, "test.db")  # never touches instance/intramural.db

import seed  # noqa: E402
from app import app  # noqa: E402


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

        from db import connect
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

    def test_writes_need_json(self):
        c = client("alex")
        self.ok(c.post("/api/teams/1/invite/reset", data="x"), 415)

    # ---------- the 6-step workflow from the project prompt ----------

    def test_full_workflow(self):
        admin, organizer = client("admin"), client("tgarcia")

        # 1. admin creates a volleyball tournament and assigns an organizer
        t = self.ok(admin.post("/api/admin/tournaments", json={"name": "Spring Volleyball", "sport_id": 1,
                                                               "bracket_size": 4}), 201)["id"]
        self.ok(admin.post(f"/api/admin/tournaments/{t}/organizers", json={"username": "tgarcia"}), 201)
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
        view = self.ok(teammate.get(f"/api/teams/{team_ids[0]}"))
        self.assertFalse(view["is_captain"])
        self.assertTrue(view["is_member"])
        self.assertIsNone(view["invite_code"])
        other = next(m for m in view["members"] if m["username"] == "dakota")
        self.ok(teammate.delete(f"/api/teams/{team_ids[0]}/members/{other['id']}", json={}), 403)  # only captains remove

        # 4. organizer approves and publishes; players can't
        self.ok(pat.post(f"/api/org/teams/{team_ids[0]}/status", json={"status": "approved"}), 403)
        for team_id in team_ids:
            self.ok(organizer.post(f"/api/org/teams/{team_id}/status", json={"status": "approved"}))
        self.ok(organizer.post(f"/api/org/tournaments/{t}/publish", json={"team_ids": team_ids}))
        # rosters lock after publishing
        self.ok(client("kai").post(f"/api/invites/{self.ok(pat.get(f'/api/teams/{team_ids[0]}'))['invite_code']}/accept",
                                   json={}), 400)

        bracket = self.ok(pat.get(f"/api/tournaments/{t}/bracket"))
        semi1, semi2 = bracket["rounds"][0]["games"]
        final = bracket["rounds"][1]["games"][0]
        self.assertEqual((semi1["team1"], semi1["team2"]), ("Team 0", "Team 3"))

        # 5. organizer enters a semifinal score: the server picks the winner and advances them
        self.ok(organizer.put(f"/api/org/games/{semi1['id']}/score", json={"score1": 18, "score2": 25}))
        # 6. a player sees it from their own account
        bracket = self.ok(client("blake").get(f"/api/tournaments/{t}/bracket"))
        self.assertEqual(bracket["rounds"][1]["games"][0]["team1"], "Team 3")

        # ties are refused
        self.ok(organizer.put(f"/api/org/games/{semi2['id']}/score", json={"score1": 20, "score2": 20}), 400)
        self.ok(organizer.put(f"/api/org/games/{semi2['id']}/score", json={"score1": 25, "score2": 10}))

        # correction before the final is played: the new winner replaces the old one
        self.ok(organizer.put(f"/api/org/games/{semi1['id']}/score", json={"score1": 25, "score2": 18}))
        final_now = self.ok(pat.get(f"/api/tournaments/{t}/bracket"))["rounds"][1]["games"][0]
        self.assertEqual((final_now["team1"], final_now["team2"]), ("Team 0", "Team 1"))

        # play the final, then try to change the semifinal winner again: refused
        self.ok(organizer.put(f"/api/org/games/{final['id']}/score", json={"score1": 2, "score2": 1}))
        self.assertEqual(self.ok(pat.get(f"/api/tournaments/{t}/bracket"))["champion"], "Team 0")
        self.ok(organizer.put(f"/api/org/games/{semi1['id']}/score", json={"score1": 1, "score2": 25}), 400)
        self.ok(organizer.delete(f"/api/org/games/{semi1['id']}/score", json={}), 400)

        # clear the final first, then the semifinal can be fixed
        self.ok(organizer.delete(f"/api/org/games/{final['id']}/score", json={}))
        self.ok(organizer.put(f"/api/org/games/{semi1['id']}/score", json={"score1": 1, "score2": 25}))
        final_now = self.ok(pat.get(f"/api/tournaments/{t}/bracket"))["rounds"][1]["games"][0]
        self.assertEqual(final_now["team1"], "Team 3")

    def test_same_account_captain_and_player(self):
        alex = client("alex")
        teams = {t["name"]: t for t in self.ok(alex.get("/api/my/teams"))}
        self.assertTrue(teams["Spike Squad"]["is_captain"])
        self.assertFalse(teams["Golden Boots"]["is_captain"])

    def test_organizer_only_runs_assigned_tournaments(self):
        admin = client("admin")
        t = self.ok(admin.post("/api/admin/tournaments", json={"name": "Other", "sport_id": 2, "bracket_size": 4}), 201)["id"]
        self.ok(client("tgarcia").get(f"/api/org/tournaments/{t}"), 403)
        self.ok(client("tgarcia").get("/api/org/tournaments/1"))

    def test_roster_limit(self):
        # volleyball max roster is 8; Spike Squad has 4
        code = self.ok(client("alex").get("/api/teams/1"))["invite_code"]
        organizer = client("tgarcia")
        self.ok(organizer.post("/api/org/tournaments/1/unpublish", json={}))
        for user in ["pat", "logan", "peyton", "sage"]:
            self.ok(client(user).post(f"/api/invites/{code}/accept", json={}))
        self.ok(client("blake").post(f"/api/invites/{code}/accept", json={}), 400)  # full

    # ---------- captains stepping down / withdrawing, rejected teams ----------

    def test_transfer_captain(self):
        sam, alex = client("sam"), client("alex")  # Golden Boots (team 5): sam captain, alex player
        self.ok(sam.delete("/api/teams/5/members/4", json={}), 400)  # sam (id 4) still can't just leave
        self.ok(alex.post("/api/teams/5/captain", json={"user_id": 3}), 403)  # only the captain
        self.ok(sam.post("/api/teams/5/captain", json={"user_id": 5}), 400)  # pat isn't on the team
        self.ok(sam.post("/api/teams/5/captain", json={"user_id": 3}))
        self.assertTrue(self.ok(alex.get("/api/teams/5"))["is_captain"])
        self.assertFalse(self.ok(sam.get("/api/teams/5"))["is_captain"])
        self.ok(sam.delete("/api/teams/5/members/4", json={}))  # now an ordinary player, sam can leave

    def test_withdraw_team(self):
        casey = client("casey")  # captain of Late Kickoff (team 7, pending, soccer is open)
        self.ok(client("riley").delete("/api/teams/7", json={}), 403)
        self.ok(casey.delete("/api/teams/7", json={}))
        self.ok(casey.get("/api/teams/7"), 404)
        # everyone on it is free again: riley registers a new team in the same tournament
        self.ok(client("riley").post("/api/tournaments/2/teams", json={"name": "Second Try"}), 201)
        # once the bracket is published, an approved team can't withdraw
        self.ok(client("alex").delete("/api/teams/1", json={}), 400)

    def test_rejected_team_can_leave_after_publish(self):
        organizer = client("tgarcia")
        self.ok(organizer.post("/api/org/tournaments/1/unpublish", json={}))
        self.ok(organizer.post("/api/org/tournaments/1/registration", json={"open": True}))
        team = self.ok(client("pat").post("/api/tournaments/1/teams", json={"name": "Too Late"}), 201)["id"]
        code = self.ok(client("pat").get(f"/api/teams/{team}"))["invite_code"]
        self.ok(client("logan").post(f"/api/invites/{code}/accept", json={}))
        self.ok(organizer.post(f"/api/org/teams/{team}/status", json={"status": "rejected"}))
        self.ok(organizer.post("/api/org/tournaments/1/publish", json={"team_ids": [1, 4, 2, 3]}))

        page = self.ok(client("logan").get(f"/api/teams/{team}"))
        self.assertTrue(page["roster_locked"])
        self.assertTrue(page["can_leave"])
        self.ok(client("logan").delete(f"/api/teams/{team}/members/21", json={}))  # logan is user 21
        self.ok(client("pat").delete(f"/api/teams/{team}", json={}))
        self.ok(client("pat").get(f"/api/teams/{team}"), 404)


if __name__ == "__main__":
    unittest.main()

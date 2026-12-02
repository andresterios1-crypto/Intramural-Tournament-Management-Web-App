"""Bracket rules. Run: python -m unittest discover tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bracket import (BracketError, build_bracket, check_clear, check_score_change, next_spot,
                     pick_winner, round_name)


def by_spot(games):
    return {(g["round"], g["slot"]): g for g in games}


class BracketTests(unittest.TestCase):
    def test_four_team_pairings(self):
        games = by_spot(build_bracket([10, 20, 30, 40], 4))
        self.assertEqual(len(games), 3)
        self.assertEqual((games[(1, 0)]["team1_id"], games[(1, 0)]["team2_id"]), (10, 40))  # 1 v 4
        self.assertEqual((games[(1, 1)]["team1_id"], games[(1, 1)]["team2_id"]), (20, 30))  # 2 v 3
        self.assertIsNone(games[(2, 0)]["team1_id"])

    def test_eight_team_pairings_keep_top_seeds_apart(self):
        games = by_spot(build_bracket(list(range(1, 9)), 8))
        self.assertEqual(len(games), 7)
        first = [(games[(1, s)]["team1_id"], games[(1, s)]["team2_id"]) for s in range(4)]
        self.assertEqual(first, [(1, 8), (4, 5), (2, 7), (3, 6)])
        # seeds 1 and 2 are in different halves (slots 0-1 vs 2-3), so they can only meet in the final

    def test_byes_go_to_top_seeds(self):
        games = by_spot(build_bracket([1, 2, 3, 4, 5, 6], 8))
        self.assertTrue(games[(1, 0)]["is_bye"])            # seed 1 has no opponent
        self.assertEqual(games[(2, 0)]["team1_id"], 1)      # and is already in round 2
        self.assertTrue(games[(1, 2)]["is_bye"])            # seed 2 too
        self.assertEqual(games[(2, 1)]["team1_id"], 2)
        self.assertFalse(games[(1, 1)]["is_bye"])           # 4 v 5 is a real game

    def test_team_count_limits(self):
        with self.assertRaises(BracketError):
            build_bracket([1, 2], 4)                        # half empty: not allowed
        with self.assertRaises(BracketError):
            build_bracket(list(range(9)), 8)
        build_bracket([1, 2, 3], 4)                         # 3 teams is fine, seed 1 gets a bye

    def test_next_spot(self):
        self.assertEqual(next_spot(1, 0, 8), (2, 0, "team1"))
        self.assertEqual(next_spot(1, 3, 8), (2, 1, "team2"))
        self.assertEqual(next_spot(2, 1, 8), (3, 0, "team2"))
        self.assertIsNone(next_spot(3, 0, 8))               # final
        self.assertIsNone(next_spot(2, 0, 4))

    def test_round_names(self):
        self.assertEqual([round_name(r, 8) for r in (1, 2, 3)], ["Quarterfinals", "Semifinals", "Final"])
        self.assertEqual([round_name(r, 4) for r in (1, 2)], ["Semifinals", "Final"])

    def test_pick_winner(self):
        game = {"team1_id": 1, "team2_id": 2}
        self.assertEqual(pick_winner(game, 25, 18), 1)
        self.assertEqual(pick_winner(game, 3, 4), 2)
        for bad in [(2, 2), (-1, 3), (1.5, 0), ("3", 1), (True, 0), (None, 1)]:
            with self.assertRaises(BracketError):
                pick_winner(game, *bad)

    def test_correction_rule(self):
        game = {"is_bye": 0, "team1_id": 1, "team2_id": 2, "winner_id": 1}
        unplayed_next = {"winner_id": None}
        played_next = {"winner_id": 1}
        check_score_change(game, unplayed_next, 2)  # winner changes, next game not played: OK
        check_score_change(game, played_next, 1)    # same winner, just new numbers: OK
        with self.assertRaises(BracketError):
            check_score_change(game, played_next, 2)  # would rewrite a later result: refused
        with self.assertRaises(BracketError):
            check_score_change({"is_bye": 0, "team1_id": 1, "team2_id": None, "winner_id": None}, None, 1)
        with self.assertRaises(BracketError):
            check_clear(game, played_next)
        check_clear(game, unplayed_next)


if __name__ == "__main__":
    unittest.main()

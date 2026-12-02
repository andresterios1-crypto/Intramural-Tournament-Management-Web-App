"""Single-elimination bracket rules. No database or Flask here, just plain
Python, so it is easy to test (tests/test_bracket.py) and to explain.

Rounds are numbered from 1. Inside a round, games are numbered by slot from 0.
The winner of (round, slot) plays next in (round + 1, slot // 2):
as team1 when slot is even, as team2 when slot is odd.
"""
import math

# First-round pairings by seed. Top seeds can only meet late in the bracket:
# with 8 teams, 1 and 2 can only meet in the final.
FIRST_ROUND = {
    4: [(1, 4), (2, 3)],
    8: [(1, 8), (4, 5), (2, 7), (3, 6)],
}


class BracketError(Exception):
    pass


def total_rounds(size):
    return int(math.log2(size))


def round_name(round_number, size):
    left = total_rounds(size) - round_number
    return {0: "Final", 1: "Semifinals", 2: "Quarterfinals"}.get(left, f"Round {round_number}")


def next_spot(round_number, slot, size):
    """Where the winner of this game goes: (round, slot, "team1" or "team2"), or None after the final."""
    if round_number >= total_rounds(size):
        return None
    return round_number + 1, slot // 2, "team1" if slot % 2 == 0 else "team2"


def check_team_count(count, size):
    # Each first-round game needs at least one real team, so more than half the bracket must be filled.
    if count > size:
        raise BracketError(f"Too many teams: this bracket holds {size}")
    if count <= size // 2:
        raise BracketError(f"A {size}-team bracket needs at least {size // 2 + 1} approved teams")


def build_bracket(team_ids, size):
    """team_ids is in seed order (seed 1 first). Returns every game in the bracket.

    Missing seeds are byes: the top seeds get them and move to round 2 straight away.
    Later-round games start empty and fill in as winners advance.
    """
    if size not in FIRST_ROUND:
        raise BracketError("Bracket size must be 4 or 8")
    check_team_count(len(team_ids), size)

    def team_for(seed):
        return team_ids[seed - 1] if seed <= len(team_ids) else None

    games = {}
    for r in range(1, total_rounds(size) + 1):
        for slot in range(size // 2 ** r):
            games[(r, slot)] = {"round": r, "slot": slot, "team1_id": None, "team2_id": None,
                                "winner_id": None, "is_bye": 0}

    for slot, (seed_a, seed_b) in enumerate(FIRST_ROUND[size]):
        game = games[(1, slot)]
        game["team1_id"], game["team2_id"] = team_for(seed_a), team_for(seed_b)
        if game["team2_id"] is None:
            # bye: the higher seed advances without playing
            game["winner_id"] = game["team1_id"]
            game["is_bye"] = 1
            r, s, side = next_spot(1, slot, size)
            games[(r, s)][side + "_id"] = game["winner_id"]

    return list(games.values())


def pick_winner(game, score1, score2):
    """Return the winning team id for these scores. Ties are not allowed."""
    for score in (score1, score2):
        if isinstance(score, bool) or not isinstance(score, int) or score < 0:
            raise BracketError("Scores must be whole numbers 0 or higher")
    if score1 == score2:
        raise BracketError("Scores can't be tied. Include overtime or penalties in the final score")
    return game["team1_id"] if score1 > score2 else game["team2_id"]


def check_score_change(game, next_game, new_winner):
    """The correction rule. Raises BracketError if this result can't be saved.

    - Both teams must be known before a score can be entered.
    - If the winner changes and the next game already has a result, refuse:
      the organizer must clear the later result first, so a mistake never
      silently changes later rounds.
    """
    if game["is_bye"]:
        raise BracketError("This was a bye, so there is no score to enter")
    if game["team1_id"] is None or game["team2_id"] is None:
        raise BracketError("Both teams must be decided before entering a score")
    if game["winner_id"] is not None and new_winner != game["winner_id"]:
        if next_game is not None and next_game["winner_id"] is not None:
            raise BracketError("The winner already played the next round. Clear that result first")


def check_clear(game, next_game):
    if game["is_bye"]:
        raise BracketError("Byes can't be cleared")
    if game["winner_id"] is None:
        raise BracketError("This game has no result yet")
    if next_game is not None and next_game["winner_id"] is not None:
        raise BracketError("The next round already has a result. Clear that one first")

ALTER TABLE game ADD COLUMN result_token TEXT;

CREATE TABLE score_report (
    game_id INTEGER NOT NULL REFERENCES game(id) ON DELETE CASCADE,
    team_id INTEGER NOT NULL REFERENCES team(id) ON DELETE CASCADE,
    reporter_user_id INTEGER NOT NULL REFERENCES user(id),
    score1 INTEGER NOT NULL CHECK (score1 BETWEEN 0 AND 9999),
    score2 INTEGER NOT NULL CHECK (score2 BETWEEN 0 AND 9999 AND score1 != score2),
    revision TEXT NOT NULL,
    PRIMARY KEY (game_id, team_id)
);

CREATE TRIGGER clear_score_reports_after_result_or_matchup_change
AFTER UPDATE OF team1_id, team2_id, winner_id ON game
WHEN OLD.team1_id IS NOT NEW.team1_id OR OLD.team2_id IS NOT NEW.team2_id OR NEW.winner_id IS NOT NULL
BEGIN
    DELETE FROM score_report WHERE game_id=NEW.id;
END;

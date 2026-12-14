-- Install on the isolated demo database for the class walkthrough.
CREATE VIEW IF NOT EXISTS demo_password_proof AS
WITH fixtures AS (
    SELECT username,
           substr(password_hash, 1, instr(password_hash, '$') - 1) AS method,
           substr(password_hash, instr(password_hash, '$') + 1) AS salt_and_digest
    FROM user
    WHERE username IN ('captain', 'captain2', 'player', 'player2')
      AND password_hash LIKE 'pbkdf2:sha256:%$%$%'
)
SELECT username,
       'PBKDF2-SHA256' AS algorithm,
       CAST(substr(method, length('pbkdf2:sha256:') + 1) AS INTEGER) AS iterations,
       substr(salt_and_digest, 1, instr(salt_and_digest, '$') - 1) AS salt,
       substr(salt_and_digest, instr(salt_and_digest, '$') + 1) AS digest
FROM fixtures;

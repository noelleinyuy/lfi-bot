import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH", Path(__file__).resolve().parent.parent / "data" / "lfi_bot.sqlite3"))

def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection

def initialize_database():
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                role TEXT DEFAULT 'user',
                added_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id TEXT UNIQUE,
                competition TEXT,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                kickoff TEXT,
                status TEXT,
                home_score INTEGER,
                away_score INTEGER
            );

            CREATE TABLE IF NOT EXISTS live_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id INTEGER NOT NULL,
                minute INTEGER,
                home_score INTEGER,
                away_score INTEGER,
                statistics_json TEXT,
                recorded_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (match_id) REFERENCES matches(id)
            );

            CREATE TABLE IF NOT EXISTS match_statistics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id INTEGER NOT NULL,
                participant_id INTEGER,
                statistic_type_id INTEGER,
                statistic_name TEXT,
                statistic_value TEXT,
                raw_json TEXT,
                FOREIGN KEY (match_id) REFERENCES matches(id),
                UNIQUE(match_id, participant_id, statistic_type_id)
            );

            CREATE TABLE IF NOT EXISTS match_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_event_id TEXT UNIQUE,
                match_id INTEGER NOT NULL,
                minute INTEGER,
                extra_minute INTEGER,
                participant_id INTEGER,
                event_type_id INTEGER,
                event_type TEXT,
                player_name TEXT,
                related_player_name TEXT,
                result TEXT,
                info TEXT,
                addition TEXT,
                rescinded TEXT,
                raw_json TEXT,
                FOREIGN KEY (match_id) REFERENCES matches(id)
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id INTEGER,
                market TEXT,
                odds REAL,
                message TEXT,
                outcome TEXT DEFAULT 'PENDING',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (match_id) REFERENCES matches(id)
            );

            -- SPEED OPTIMIZATIONS
            CREATE INDEX IF NOT EXISTS idx_home_team ON matches(home_team);
            CREATE INDEX IF NOT EXISTS idx_away_team ON matches(away_team);
            CREATE INDEX IF NOT EXISTS idx_status ON matches(status);
            CREATE INDEX IF NOT EXISTS idx_provider_id ON matches(provider_id);
        """)

def seed_admin(user_id):
    with get_connection() as conn:
        conn.execute("INSERT OR IGNORE INTO users (user_id, role) VALUES (?, 'admin')", (user_id,))

if __name__ == "__main__":
    initialize_database()
    print(f"Database initialized: {DB_PATH}")


from lfi_bot.database import get_connection

conn = get_connection()

rows = conn.execute("""
    SELECT team, COUNT(*) AS total
    FROM (
        SELECT home_team AS team
        FROM matches
        WHERE status = 'Full Time'

        UNION ALL

        SELECT away_team AS team
        FROM matches
        WHERE status = 'Full Time'
    )
    GROUP BY team
""").fetchall()

print("Teams with 5+ matches:", sum(r["total"] >= 5 for r in rows))
print("Teams with 20+ matches:", sum(r["total"] >= 20 for r in rows))
print("Total teams:", len(rows))

conn.close()

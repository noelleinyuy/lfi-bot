from lfi_bot.sportmonks import request_fixtures
from datetime import date

print(f"Checking ALL fixtures for {date.today()}...")
all_fixtures = request_fixtures(f"fixtures/date/{date.today().isoformat()}", {"include": "league"})
print(f"Total matches globally today: {len(all_fixtures)}")

if len(all_fixtures) > 0:
    print("\nSample of what is playing today:")
    for f in all_fixtures[:5]:
        league = f.get("league") or {}
        print(f"- {league.get('name')} (ID: {f.get('league_id')})")

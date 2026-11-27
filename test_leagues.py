import requests
from lfi_bot.config import SPORTMONKS_API_TOKEN

BASE_URL = "https://api.sportmonks.com/v3/football"

def test_league(league_id, name):
    # We query a known past date to bypass the 2026 clock issue
    url = f"{BASE_URL}/fixtures/between/2024-01-01/2024-01-31"
    params = {
        "api_token": SPORTMONKS_API_TOKEN,
        "filters": f"fixtureLeagues:{league_id}",
        "include": "participants;scores;league"
    }
    
    res = requests.get(url, params=params).json()
    
    if res.get("errors"):
        print(f"❌ {name} (ID: {league_id}) | Error: {res['errors']}")
    else:
        fixtures = res.get("data", [])
        print(f"✅ {name} (ID: {league_id}) | Fixtures found in Jan 2024: {len(fixtures)}")

test_league(8, "Premier League")
test_league(564, "La Liga")
test_league(384, "Serie A")
test_league(301, "Ligue 1")

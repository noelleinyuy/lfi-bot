import requests
from lfi_bot.config import SPORTMONKS_API_TOKEN

# We will use a known fixture ID from your database to test
# (This queries the first match in your DB to get a valid ID)
from lfi_bot.database import get_connection
with get_connection() as conn:
    fixture = conn.execute("SELECT provider_id FROM matches LIMIT 1").fetchone()
    fixture_id = fixture["provider_id"]

print(f"Testing Odds API for Fixture ID: {fixture_id}")

url = f"https://api.sportmonks.com/v3/football/odds/pre-match/fixtures/{fixture_id}"
params = {"api_token": SPORTMONKS_API_TOKEN}

try:
    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    data = response.json()
    
    if data.get("errors"):
        print("\n❌ API returned an error (Likely a subscription tier issue):")
        print(data["errors"])
    elif data.get("data"):
        print("\n✅ SUCCESS! Odds data is available.")
        print(f"Received {len(data['data'])} odds records.")
        # Print the first record just to see the structure
        print("\nSample Odds Data:")
        print(data["data"][0])
    else:
        print("\n⚠️ Request succeeded, but no odds data was returned for this fixture.")
        
except Exception as e:
    print(f"\n❌ Failed to connect: {e}")

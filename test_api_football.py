import requests

# Your test API key
API_KEY = "fb_live_0UKP3fqoD6SC61zJjVr6RPM42j1TFZJe"
BASE_URL = "https://v3.football.api-sports.io"

# API-Football uses a header, not a URL parameter
headers = {
    "x-apisports-key": API_KEY
}

def test_status():
    print("--- Testing API-Football Status ---")
    response = requests.get(f"{BASE_URL}/status", headers=headers)
    if response.status_code == 200:
        data = response.json()
        if data.get("errors"):
            print("❌ API returned errors:", data["errors"])
            return
        print("✅ API Key is valid!")
        print(f"Plan: {data.get('subscription', {}).get('plan')}")
        print(f"Requests Used Today: {data.get('requests', {}).get('current')} / {data.get('requests', {}).get('limit_day')}")
    else:
        print(f"❌ Error connecting to API: {response.status_code}")
        print(response.text)

def test_leagues():
    print("\n--- Testing League Coverage ---")
    # These are API-Football's League IDs, which are different from Sportmonks!
    leagues = {
        39: "Premier League (England)",
        78: "Bundesliga (Germany)",
        140: "La Liga (Spain)",
        135: "Serie A (Italy)",
        61: "Ligue 1 (France)",
        119: "Superliga (Denmark)",
        179: "Premiership (Scotland)"
    }
    
    for lid, lname in leagues.items():
        # We test the 2023 season (2024 might not be fully available on free plans)
        response = requests.get(f"{BASE_URL}/leagues?id={lid}&season=2023", headers=headers)
        if response.status_code == 200:
            data = response.json()
            if data.get("results", 0) > 0:
                print(f"✅ {lname} (ID: {lid}) - Available")
            else:
                print(f"❌ {lname} (ID: {lid}) - Not found/Unauthorized")
        else:
            print(f"❌ {lname} - API Error")

if __name__ == "__main__":
    test_status()
    test_leagues()

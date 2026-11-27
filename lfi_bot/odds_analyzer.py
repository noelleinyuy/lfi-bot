import requests
from .config import SPORTMONKS_API_TOKEN

BASE_URL = "https://api.sportmonks.com/v3/football"

def get_over_15_odds(fixture_id):
    """
    Fetches pre-match/live odds for a specific fixture and returns 
    the best available odds for Over 1.5 Goals.
    """
    url = f"{BASE_URL}/odds/pre-match/fixtures/{fixture_id}"
    params = {"api_token": SPORTMONKS_API_TOKEN}
    
    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json().get("data", [])
        
        best_odds = None
        
        for record in data:
            # Look for the Over/Under market, Over 1.5 specifically
            market = record.get("market_description", "").lower()
            name = record.get("name", "").lower()
            total = str(record.get("total", ""))
            
            # Sportmonks usually uses "Goals Over/Under" and total="1.5"
            if ("over/under" in market or "goals" in market) and name == "over" and total == "1.5":
                try:
                    value = float(record.get("value"))
                    if best_odds is None or value > best_odds:
                        best_odds = value
                except (ValueError, TypeError):
                    continue
                    
        return best_odds if best_odds else "N/A"
        
    except Exception as e:
        print(f"Error fetching odds: {e}")
        return "N/A"

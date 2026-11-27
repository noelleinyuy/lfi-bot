import math
from .team_analysis import analyze_team

def poisson_probability(k, lam):
    return (math.pow(lam, k) * math.exp(-lam)) / math.factorial(k)

def predict_match(home_team, away_team):
    home_stats = analyze_team(home_team, 20)
    away_stats = analyze_team(away_team, 20)

    if not home_stats or not away_stats:
        return None

    home_avg_scored = home_stats['home_goals_scored'] / home_stats['home_matches'] if home_stats['home_matches'] > 0 else home_stats['average_scored']
    away_avg_conceded = away_stats['away_goals_conceded'] / away_stats['away_matches'] if away_stats['away_matches'] > 0 else away_stats['average_conceded']
    home_xg = (home_avg_scored + away_avg_conceded) / 2

    away_avg_scored = away_stats['away_goals_scored'] / away_stats['away_matches'] if away_stats['away_matches'] > 0 else away_stats['average_scored']
    home_avg_conceded = home_stats['home_goals_conceded'] / home_stats['home_matches'] if home_stats['home_matches'] > 0 else home_stats['average_conceded']
    away_xg = (away_avg_scored + home_avg_conceded) / 2

    total_xg = home_xg + away_xg

    home_probs = [poisson_probability(i, home_xg) for i in range(6)]
    away_probs = [poisson_probability(i, away_xg) for i in range(6)]

    home_win = sum(home_probs[i] * sum(away_probs[:i]) for i in range(1, 6))
    away_win = sum(away_probs[i] * sum(home_probs[:i]) for i in range(1, 6))
    draw = 1 - home_win - away_win

    p_0_goals = poisson_probability(0, total_xg)
    p_1_goal = poisson_probability(1, total_xg)
    
    over_15 = 1 - (p_0_goals + p_1_goal)
    under_15 = p_0_goals + p_1_goal

    p_2_goals = poisson_probability(2, total_xg)
    over_25 = 1 - (p_0_goals + p_1_goal + p_2_goals)
    under_25 = p_0_goals + p_1_goal + p_2_goals

    btts = (1 - home_probs[0]) * (1 - away_probs[0])

    # Calculate Exact Score Probabilities
    score_probs = []
    for i in range(5): # 0 to 4 goals
        for j in range(5):
            prob = home_probs[i] * away_probs[j]
            score_probs.append((f"{i}-{j}", round(prob * 100, 1)))
            
    score_probs.sort(key=lambda x: x[1], reverse=True)
    top_3_scores = score_probs[:3]

    return {
        "home_team": home_team,
        "away_team": away_team,
        "home_xg": round(home_xg, 2),
        "away_xg": round(away_xg, 2),
        "total_xg": round(total_xg, 2),
        "home_win_prob": round(home_win * 100, 1),
        "draw_prob": round(draw * 100, 1),
        "away_win_prob": round(away_win * 100, 1),
        "over_15_prob": round(over_15 * 100, 1),
        "over_25_prob": round(over_25 * 100, 1),
        "under_25_prob": round(under_25 * 100, 1),
        "btts_prob": round(btts * 100, 1),
        "top_scores": top_3_scores
    }

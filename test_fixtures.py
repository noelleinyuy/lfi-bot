import unittest
from datetime import date
from unittest.mock import patch

from lfi_bot.results_tracker import LEAGUES
from lfi_bot.sportmonks import TRACKED_LEAGUES, get_fixtures


class FixtureLookupTests(unittest.TestCase):
    @patch("lfi_bot.sportmonks.request_fixtures")
    def test_includes_all_tracked_leagues(self, request_fixtures):
        fixtures = [{"id": league_id, "league_id": league_id} for league_id in LEAGUES]
        fixtures.append({"id": 999, "league_id": 999})
        list_league_fixture = {"id": 1000, "league": [{"id": LEAGUES[0]}]}
        fixtures.append(list_league_fixture)
        request_fixtures.return_value = fixtures

        result = get_fixtures("2026-11-29")

        self.assertEqual(len(result), len(LEAGUES) + 1)
        self.assertIn(list_league_fixture, result)
        self.assertEqual(LEAGUES, TRACKED_LEAGUES)
        request_fixtures.assert_called_once_with(
            "fixtures/date/2026-11-29",
            {"include": "participants;scores;state;league"},
        )

    @patch("lfi_bot.sportmonks.request_fixtures")
    def test_defaults_to_today(self, request_fixtures):
        request_fixtures.return_value = []

        get_fixtures()

        self.assertEqual(
            request_fixtures.call_args.args[0],
            f"fixtures/date/{date.today().isoformat()}",
        )


if __name__ == "__main__":
    unittest.main()

"""Recheck a changed saved MLB report against the exact official game data."""
import requests
from mlb_policy import official_links, validate_game_data


def verify_report(league, game, field, url):
    if league != "MLB" or url != official_links(game["id"]).get(field):
        return False
    with requests.Session() as session:
        return validate_game_data(session, game["id"])[0]

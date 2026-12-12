"""Every request to start.gg's API.

Needs a start.gg token: STARTGG_TOKEN=... in a .env file in the main folder, or in the environment.
start.gg allows 80 requests a minute, so ask() waits a little between requests.
"""

import json
import os
import time

import requests

from settings import CONFIG, PROJECT_SLUG, ROOT

API = "https://api.start.gg/gql/alpha"
GAMES = CONFIG["scraper"]["games"]
SECONDS_BETWEEN_REQUESTS = 1.1

session = requests.Session()
session.headers["User-Agent"] = PROJECT_SLUG
last_request = 0


def log_in():
    token = os.environ.get("STARTGG_TOKEN")

    env_file = ROOT / ".env"
    if not token and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("STARTGG_TOKEN="):
                token = line.split("=", 1)[1].strip().strip('"')

    if not token:
        raise SystemExit(
            "Put STARTGG_TOKEN=your token in a .env file in the main folder."
        )
    session.headers["Authorization"] = f"Bearer {token}"


def ask(query, variables=None):
    global last_request

    for attempt in range(8):
        wait = last_request + SECONDS_BETWEEN_REQUESTS - time.time()
        if wait > 0:
            time.sleep(wait)
        last_request = time.time()

        try:
            response = session.post(
                API, json={"query": query, "variables": variables or {}}, timeout=30
            )
        except requests.RequestException:
            response = None

        # rate limited, or start.gg is having a moment. wait longer each time, up to a minute
        if (
            response is None
            or response.status_code == 429
            or response.status_code >= 500
        ):
            time.sleep(min(60, 5 * 2**attempt))
            continue

        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            raise RuntimeError(body["errors"][0]["message"])
        return body["data"]

    raise RuntimeError("start.gg kept failing")


def ask_all_pages(query, variables, path, per_page):
    """Every item of a paged query. path is where the page is in the answer, like ['event', 'sets']."""
    items = []
    page = 1
    while True:
        try:
            data = ask(query, {**variables, "page": page, "perPage": per_page})
        except RuntimeError as error:
            # start.gg turns down a page with too much in it. start over with smaller pages
            if "complex" in str(error).lower() and per_page > 3:
                return ask_all_pages(query, variables, path, per_page // 2)
            raise

        for key in path:
            data = data.get(key) or {}
        items += data.get("nodes") or []

        total_pages = (data.get("pageInfo") or {}).get("totalPages") or 0
        if page >= total_pages:
            return items
        page += 1


# what gets saved about each tournament and its brackets (start.gg calls a bracket an event)
TOURNAMENT_FIELDS = f"""
    id name slug startAt city addrState venueName venueAddress lat lng isOnline
    owner {{ id slug player {{ gamerTag }} }}
    events(filter: {{ videogameId: {GAMES} }}) {{
        id name slug numEntrants isOnline
        videogame {{ id displayName }}
        teamRosterSize {{ maxPlayers }}
    }}
"""


def search_tournaments(search, when="past"):
    """Tournaments with one of our games. search is start.gg's filter, like a place or a name, and when is past or
    upcoming."""
    query = f"""
        query ($page: Int!, $perPage: Int!, $filter: TournamentPageFilter!) {{
            tournaments(query: {{ page: $page, perPage: $perPage, sortBy: "startAt asc", filter: $filter }}) {{
                pageInfo {{ totalPages }}
                nodes {{ {TOURNAMENT_FIELDS} }}
            }}
        }}"""
    search = {when: True, "videogameIds": GAMES, **search}
    return ask_all_pages(query, {"filter": search}, ["tournaments"], per_page=40)


def tournaments_run_by(user_id, when="past"):
    """Every tournament a start.gg user is an admin of. when is past or upcoming."""
    query = f"""
        query ($id: ID!, $page: Int!, $perPage: Int!) {{
            user(id: $id) {{
                tournaments(query: {{
                    page: $page, perPage: $perPage,
                    filter: {{ {when}: true, tournamentView: "admin", videogameId: {GAMES} }}
                }}) {{
                    pageInfo {{ totalPages }}
                    nodes {{ {TOURNAMENT_FIELDS} }}
                }}
            }}
        }}"""
    return ask_all_pages(query, {"id": user_id}, ["user", "tournaments"], per_page=40)


def tournament(slug):
    query = f"query ($slug: String!) {{ tournament(slug: $slug) {{ {TOURNAMENT_FIELDS} }} }}"
    return ask(query, {"slug": slug})["tournament"]


def standings(event_id):
    """Where everyone in a bracket finished, with their seed."""
    query = """
        query ($id: ID!, $page: Int!, $perPage: Int!) {
            event(id: $id) {
                standings(query: { page: $page, perPage: $perPage }) {
                    pageInfo { totalPages }
                    nodes {
                        placement
                        entrant {
                            id initialSeedNum
                            participants { player { id gamerTag } user { slug } }
                        }
                    }
                }
            }
        }"""
    rows = ask_all_pages(query, {"id": event_id}, ["event", "standings"], per_page=64)

    result = []
    for row in rows:
        entrant = row["entrant"]
        players = []
        for person in entrant["participants"]:
            player = person["player"] or {}
            user = person["user"] or {}
            players.append(
                {
                    "id": player.get("id"),
                    "tag": player.get("gamerTag"),
                    "user": user.get("slug"),
                }
            )

        result.append(
            {
                "entrant": entrant["id"],
                "seed": entrant["initialSeedNum"],
                "place": row["placement"],
                "players": players,
            }
        )
    return result


def sets(event_id):
    """Every set played in a bracket, with the score and the characters in each game."""
    query = """
        query ($id: ID!, $page: Int!, $perPage: Int!) {
            event(id: $id) {
                sets(page: $page, perPage: $perPage, sortType: STANDARD) {
                    pageInfo { totalPages }
                    nodes {
                        winnerId round
                        slots { entrant { id } standing { stats { score { value } } } }
                        games { winnerId selections { entrant { id } character { name } } }
                    }
                }
            }
        }"""
    rows = ask_all_pages(query, {"id": event_id}, ["event", "sets"], per_page=24)

    result = []
    for row in rows:
        # byes and sets nobody played have no winner or an empty slot
        if not row["winnerId"] or not all(slot["entrant"] for slot in row["slots"]):
            continue

        scores = []
        for slot in row["slots"]:
            stats = (slot["standing"] or {}).get("stats") or {}
            scores.append((stats.get("score") or {}).get("value"))

        games = []
        for game in row["games"] or []:
            characters = {}
            for pick in game["selections"] or []:
                if pick["character"]:
                    characters[pick["entrant"]["id"]] = pick["character"]["name"]
            games.append({"winner": game["winnerId"], "chars": characters})

        result.append(
            {
                "winner": row["winnerId"],
                "round": row["round"],
                "entrants": [slot["entrant"]["id"] for slot in row["slots"]],
                "scores": scores,
                "games": games,
            }
        )
    return result


def locations(user_slugs):
    """The city, state and country on each of these start.gg profiles, in one request."""
    parts = []
    for i, slug in enumerate(user_slugs):
        parts.append(
            f"u{i}: user(slug: {json.dumps(slug)}) {{ location {{ city state country }} }}"
        )
    data = ask("query { " + " ".join(parts) + " }")

    result = {}
    for i, slug in enumerate(user_slugs):
        user = data.get(f"u{i}") or {}
        result[slug] = user.get("location") or {}
    return result


def character_icons(game_id):
    """A game's name, and the link to each of its characters' icons."""
    query = """
        query ($id: ID!) {
            videogame(id: $id) { displayName characters { name images { url type } } }
        }"""
    game = ask(query, {"id": game_id})["videogame"] or {}

    icons = {}
    for character in game.get("characters") or []:
        images = character["images"] or []
        icon = next(
            (image["url"] for image in images if image["type"] == "stockIcon"), None
        )
        icons[character["name"]] = icon or (images[0]["url"] if images else None)
    return game.get("displayName"), icons

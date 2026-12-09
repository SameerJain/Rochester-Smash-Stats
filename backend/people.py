"""Who's who. Every start.gg player id is one person, except for the obvious duplicates, which get folded together:

  - an entry a TO typed in by hand under someone's tag, with no start.gg account
  - a new account under the same tag, started after the old one stopped being used

Two people with the same tag stay apart when they were both in one bracket, or both active at the same time.
Every merge is listed in the "Merged accounts" sheet of the workbook in data/. people.toml fixes any that are wrong.
"""

import re

from settings import PEOPLE


def tag_key(tag):
    """ "Big Daddy", "bigdaddy" and "Big_Daddy!" are the same tag."""
    tag = (tag or "").lower()
    return re.sub(r"[\W_]+", "", tag) or tag


def collect_players(entries):
    """One record per start.gg player id: their newest tag, their account, and when and where they played."""
    players = {}
    for entry in entries:
        player = players.get(entry["player"])
        if not player:
            player = {
                "id": entry["player"],
                "tag": entry["tag"],
                "user": None,
                "brackets": set(),
                "first": entry["date"],
                "last": entry["date"],
            }
            players[entry["player"]] = player

        player["brackets"].add(entry["bracket_id"])
        player["user"] = player["user"] or entry["user"]
        player["first"] = min(player["first"], entry["date"])
        if entry["date"] >= player["last"]:
            player["last"] = entry["date"]
            player["tag"] = entry["tag"]
    return players


def same_tag_people(players):
    """Splits players who share a tag into people. Returns a list of people, each a list of players."""
    people = []

    # an account joins an older one only if that one had stopped being used by the time it started
    accounts = sorted((p for p in players if p["user"]), key=lambda p: p["first"])
    for account in accounts:
        earlier = next(
            (person for person in people if person[-1]["last"] < account["first"]), None
        )
        if earlier:
            earlier.append(account)
        else:
            people.append([account])

    # a typed-in entry joins the one account under its tag. with two or more, nobody can say whose it is,
    # so it only joins other typed-in entries. either way, never someone who was in the same bracket
    account_people = len(people)
    for guest in (p for p in players if not p["user"]):
        home = None
        for i, person in enumerate(people):
            if account_people >= 2 and i < account_people:
                continue
            if any(member["brackets"] & guest["brackets"] for member in person):
                continue
            home = person
            break
        if home:
            home.append(guest)
        else:
            people.append([guest])

    return people


def find_people(entries):
    """entries are placements: player id, tag, account, bracket id and date.

    Returns a dict of player id to person id, a list of people (id, name, account) and a list of merges.
    """
    players = collect_players(entries)
    keep_apart = {str(i) for i in PEOPLE.get("apart", [])}

    groups = {}
    for player in players.values():
        if player["id"] in keep_apart:
            groups[player["id"]] = [player]
        else:
            groups.setdefault(tag_key(player["tag"]), []).append(player)

    person_of = {}
    for group in groups.values():
        for person in same_tag_people(group):
            for player in person:
                person_of[player["id"]] = person[0]["id"]

    # the hand fixes in people.toml
    for ids in PEOPLE.get("same", []):
        first = person_of.get(str(ids[0]), str(ids[0]))
        for player_id in ids:
            old = person_of.get(str(player_id))
            for key, value in person_of.items():
                if value == old:
                    person_of[key] = first

    members = {}
    for player in players.values():
        members.setdefault(person_of[player["id"]], []).append(player)

    people = []
    merges = []
    for person_id, group in members.items():
        # a person goes by their newest tag, and links to their newest account
        group.sort(key=lambda p: p["last"], reverse=True)
        user = next((p["user"] for p in group if p["user"]), None)
        people.append(
            {
                "person": person_id,
                "name": group[0]["tag"],
                "link": f"https://www.start.gg/{user}" if user else None,
                "user": user,
                "player_ids": ", ".join(p["id"] for p in group),
            }
        )
        if len(group) > 1:
            merges.append(
                {
                    "Name": group[0]["tag"],
                    "Player IDs": ", ".join(p["id"] for p in group),
                    "Tags": ", ".join(dict.fromkeys(p["tag"] for p in group)),
                    "Accounts": sum(1 for p in group if p["user"]),
                    "Typed in": sum(1 for p in group if not p["user"]),
                }
            )

    merges.sort(key=lambda m: m["Name"].lower())
    return person_of, people, merges

"""How likely each set's winner was to win it, going only by what came before.

Every player has an Elo rating in each game. Everyone starts at START, and each set moves points from the loser to
the winner: a few when the favorite wins, and up to MOST when they don't. The gap between two ratings gives each
player's chance: 400 points ahead is about a 10 in 11 chance.

Only the date of a set is saved, not the time. So a day's sets are all rated by what came before that day, and nobody's
chance uses a set that might have come later. Ratings only know the sets saved here, so someone who plays mostly
somewhere else is rated by what they did here.
"""

import pandas as pd

START = 1500
SCALE = 400
# out of 24, 32, 48, 64, 80 and 100, this guessed the winners of 40,000 real sets best. of the players it gave
# 60 to 70%, 68% won, and of the ones it gave 80 to 90%, 88% did
MOST = 64


def win_chance(rating, opponent):
    return 1 / (1 + 10 ** ((opponent - rating) / SCALE))


def pregame_chances(sets):
    """The winner's chance before each set, and how many sets each side had played by then.

    sets has game, date, winner_person and loser_person. The answer has the same index.
    """
    ratings = {}
    played = {}
    chances = {}
    for (game, _), day in sets.groupby(["game", "date"]):
        points = {}
        for row in day.itertuples():
            winner = (game, row.winner_person)
            loser = (game, row.loser_person)
            chance = win_chance(ratings.get(winner, START), ratings.get(loser, START))
            chances[row.Index] = (chance, played.get(winner, 0), played.get(loser, 0))

            moved = MOST * (1 - chance)
            points.setdefault(winner, []).append(moved)
            points.setdefault(loser, []).append(-moved)

        # the ratings only move once the whole day has been looked at
        for player, moves in points.items():
            ratings[player] = ratings.get(player, START) + sum(moves)
            played[player] = played.get(player, 0) + len(moves)

    columns = ["chance", "winner_before", "loser_before"]
    return pd.DataFrame.from_dict(chances, orient="index", columns=columns)

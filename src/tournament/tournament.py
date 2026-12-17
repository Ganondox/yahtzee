"""Deterministic round-robin scheduling and standings."""

import csv
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from typing import Iterable, TextIO


@dataclass(frozen=True)
class ScheduledMatch:
    match_id: str
    entrants: tuple[int, int]
    dice_seed: int
    agent_seeds: tuple[int, int]

    def record(self, names: tuple[str, ...], seed: int, scores: tuple[int, int]) -> dict:
        tied = scores[0] == scores[1]
        return {
            "match_id": self.match_id,
            "tournament_seed": seed,
            "dice_seed": self.dice_seed,
            "seats": [
                {
                    "seat": seat,
                    "entrant": entrant,
                    "agent": names[entrant - 1],
                    "agent_seed": agent_seed,
                    "score": score,
                }
                for seat, (entrant, agent_seed, score) in enumerate(
                    zip(self.entrants, self.agent_seeds, scores)
                )
            ],
            "winner": None if tied else self.entrants[int(scores[1] > scores[0])],
            "tie": tied,
        }


def _derive_seed(seed: int, match_id: str, stream: str) -> int:
    digest = sha256(f"{seed}:{match_id}:{stream}".encode("ascii")).digest()
    return int.from_bytes(digest[:8], "big")


def schedule_matches(
    entrant_count: int, games_per_pair: int, seed: int
) -> tuple[ScheduledMatch, ...]:
    """Assign one-based entrant IDs and alternate seats within each pairing."""
    if entrant_count < 2 or games_per_pair < 1:
        raise ValueError("A tournament requires at least two entrants and one game per pair.")

    matches = []
    for first, second in combinations(range(1, entrant_count + 1), 2):
        for game in range(1, games_per_pair + 1):
            match_id = f"{first}-{second}-{game}"
            left, right = (first, second) if game % 2 else (second, first)
            matches.append(
                ScheduledMatch(
                    match_id,
                    (left, right),
                    _derive_seed(seed, match_id, "dice"),
                    (
                        _derive_seed(seed, match_id, f"agent-{left}"),
                        _derive_seed(seed, match_id, f"agent-{right}"),
                    ),
                )
            )
    return tuple(matches)


@dataclass
class Standing:
    entrant: int
    agent: str
    wins: int = 0
    ties: int = 0
    losses: int = 0
    total_points: int = 0

    @property
    def games(self) -> int:
        return self.wins + self.ties + self.losses

    @property
    def average_score(self) -> float:
        return self.total_points / self.games

    def record(self, score: int, opponent_score: int) -> None:
        self.total_points += score
        if score > opponent_score:
            self.wins += 1
        elif score == opponent_score:
            self.ties += 1
        else:
            self.losses += 1


def write_standings(file: TextIO, names: tuple[str, ...], records: Iterable[dict]) -> None:
    standings = {entrant: Standing(entrant, name) for entrant, name in enumerate(names, start=1)}
    for record in records:
        first, second = record["seats"]
        standings[first["entrant"]].record(first["score"], second["score"])
        standings[second["entrant"]].record(second["score"], first["score"])

    writer = csv.writer(file)
    writer.writerow(("entrant", "agent", "games", "wins", "ties", "losses", "average_score"))
    ranked = sorted(standings.values(), key=lambda row: (-row.wins, -row.average_score, row.entrant))
    for row in ranked:
        writer.writerow(
            (row.entrant, row.agent, row.games, row.wins, row.ties, row.losses, row.average_score)
        )

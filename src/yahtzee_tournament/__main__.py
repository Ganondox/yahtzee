"""Run automated matches from the terminal."""

import argparse
import json
from contextlib import ExitStack
from dataclasses import asdict
from functools import partial
from pathlib import Path
from random import Random
from typing import TextIO

from .agents import RandomLegalAgent, SolverAgent
from .match import CompletedRound, play_match


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one or more automated Yahtzee matches.")
    parser.add_argument(
        "--agents", nargs="+", choices=("random", "solver"), default=["random", "solver"]
    )
    parser.add_argument("--games", type=int, default=1, help="Number of games to play (default: 1).")
    parser.add_argument("--seed", type=int, help="Seed both the dice and random agents.")
    parser.add_argument("--print-rounds", action="store_true", help="Print each completed round.")
    parser.add_argument("--round-log", type=Path, metavar="PATH", help="Write rounds to a new JSONL file.")
    args = parser.parse_args()
    if len(args.agents) < 2:
        parser.error("--agents requires at least two agents")
    if args.games < 1:
        parser.error("--games must be at least 1")

    with ExitStack() as stack:
        round_log = None
        if args.round_log is not None:
            try:
                round_log = stack.enter_context(args.round_log.open("x", encoding="utf-8"))
            except OSError as exc:
                parser.error(f"--round-log: {exc}")
        _run_series(args, round_log)


def _run_series(args: argparse.Namespace, round_log: TextIO | None) -> None:
    game_rng = Random(args.seed)
    agent_rng = Random(f"agents:{args.seed}" if args.seed is not None else None)
    labels = [f"seat {seat} ({name})" for seat, name in enumerate(args.agents)]
    wins = [0] * len(labels)
    points = [0] * len(labels)
    ties = 0

    for game in range(1, args.games + 1):
        if args.games > 1:
            print(f"Game {game}/{args.games}", flush=True)
        agents = [
            RandomLegalAgent(seed=agent_rng.getrandbits(128)) if name == "random" else SolverAgent()
            for name in args.agents
        ]
        seed = args.seed if game == 1 else game_rng.getrandbits(128)
        on_round = None
        if args.print_rounds or round_log is not None:
            on_round = partial(
                _write_round,
                game=game,
                agent_names=args.agents,
                print_rounds=args.print_rounds,
                round_log=round_log,
            )
        result = play_match(agents, seed=seed, on_round=on_round)

        for seat, scorecard in enumerate(result.scorecards):
            points[seat] += scorecard.total
            print(f"{labels[seat]}: {scorecard.total}")
        winners = result.winners
        if len(winners) == 1:
            winner, = winners
            wins[winner] += 1
            print(f"Winner: {labels[winner]}")
        else:
            ties += 1
            print("Tie: " + ", ".join(labels[seat] for seat in winners))

    if args.games > 1:
        print("\nStandings")
        for label, win_count, point_total in zip(labels, wins, points):
            print(f"{label}: {win_count} wins, {point_total} total points")
        print(f"Tied games: {ties}")


def _write_round(
    completed: CompletedRound,
    *,
    game: int,
    agent_names: list[str],
    print_rounds: bool,
    round_log: TextIO | None,
) -> None:
    if round_log is not None:
        record = {
            "game": game,
            "round": completed.round_number,
            "scores": [
                {"agent": agent_names[score.seat], **asdict(score)} for score in completed.scores
            ],
        }
        print(json.dumps(record), file=round_log, flush=True)

    if print_rounds:
        lines = [f"Game {game}, round {completed.round_number}"]
        for score in completed.scores:
            lines.append(
                f"  seat {score.seat} ({agent_names[score.seat]}): "
                f"{score.category} +{score.points} (total {score.total})"
            )
        print("\n".join(lines), flush=True)


if __name__ == "__main__":
    main()

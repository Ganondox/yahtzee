"""Run automated matches from the terminal."""

import argparse
import json
import sys
from contextlib import ExitStack
from dataclasses import asdict
from functools import partial
from pathlib import Path
from random import Random
from secrets import randbits
from typing import Iterable, Iterator, TextIO

from agents import AGENT_NAMES, DEFAULT_AGENT_NAMES, RandomGreedyAgent, RandomLegalAgent, SolverAgent
from .array import ArrayPlan, atomic_text, merge_records, merge_round_logs, round_shard_path, shard_path
from .match import Agent, CompletedRound, play_match
from .tournament import ScheduledMatch, schedule_matches, write_standings

ARRAY_COMMANDS = ("array-plan", "array-worker", "array-merge")


def main() -> None:
    argv = sys.argv[1:]
    if argv and argv[0] in ARRAY_COMMANDS:
        _array_command(argv[0], argv[1:])
        return
    tournament = argv[:1] == ["run"]
    parser = argparse.ArgumentParser(
        prog="python scripts/tournament.py" + (" run" if tournament else ""),
        description="Run a round-robin tournament." if tournament else "Run automated matches.",
        epilog=None if tournament else (
            "Use 'run --help' for tournaments or 'array-plan --help' for Slurm arrays."
        ),
    )
    parser.add_argument(
        "--agents", nargs="+", choices=AGENT_NAMES, default=list(DEFAULT_AGENT_NAMES)
    )
    parser.add_argument(
        "--games", type=int, default=1,
        help="Games per pairing (default: 1)." if tournament else "Games to play (default: 1).",
    )
    parser.add_argument("--seed", type=int, help="Seed both the dice and random agents.")
    parser.add_argument("--print-rounds", action="store_true", help="Print each completed round.")
    parser.add_argument("--round-log", type=Path, metavar="PATH", help="Write rounds to a new JSONL file.")
    if tournament:
        parser.add_argument(
            "--output-dir", type=Path, default=Path("results/tournament"),
            help="New directory for match records and standings (default: results/tournament).",
        )
        parser.add_argument(
            "--log-rounds", action="store_true", help="Save rounds.jsonl in the output directory."
        )
    args = parser.parse_args(argv[1:] if tournament else argv)
    if len(args.agents) < 2:
        parser.error("--agents requires at least two agents")
    if args.games < 1:
        parser.error("--games must be at least 1")
    if tournament and args.log_rounds and args.round_log is None:
        args.round_log = args.output_dir / "rounds.jsonl"
    if args.round_log is not None and args.round_log.exists():
        parser.error(f"--round-log already exists: {args.round_log}")

    with ExitStack() as stack:
        try:
            if tournament:
                matches_path = args.output_dir / "matches.jsonl"
                standings_path = args.output_dir / "standings.csv"
                if args.round_log is not None and args.round_log.resolve() in (
                    matches_path.resolve(), standings_path.resolve()
                ):
                    parser.error("--round-log must be separate from matches.jsonl and standings.csv")
                args.output_dir.mkdir(parents=True)
            round_log = None
            if args.round_log is not None:
                round_log = stack.enter_context(args.round_log.open("x", encoding="utf-8", newline=""))
            if tournament:
                match_log = stack.enter_context(matches_path.open("x", encoding="utf-8", newline=""))
                standings_file = stack.enter_context(
                    standings_path.open("x", encoding="utf-8", newline="")
                )
        except OSError as exc:
            parser.error(str(exc))

        if tournament:
            _run_tournament(args, round_log, match_log, standings_file)
        else:
            _run_series(args, round_log)


def _make_agent(name: str, seed: int) -> Agent:
    if name == "random":
        return RandomLegalAgent(seed=seed)
    if name == "random-greedy":
        return RandomGreedyAgent(seed=seed)
    if name == "solver":
        return SolverAgent()
    raise ValueError(f"Unknown agent: {name}")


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
            _make_agent(name, agent_rng.getrandbits(128) if name != "solver" else 0)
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


def _run_tournament(
    args: argparse.Namespace,
    round_log: TextIO | None,
    match_log: TextIO,
    standings_file: TextIO,
) -> None:
    seed = args.seed if args.seed is not None else randbits(64)
    names = tuple(args.agents)
    schedule = schedule_matches(len(names), args.games, seed)
    print(f"Tournament seed: {seed}", flush=True)
    records = _play_schedule(
        enumerate(schedule, start=1), names, seed, len(schedule),
        args.print_rounds, round_log, match_log,
    )
    write_standings(standings_file, names, records)
    print(f"Results saved in {args.output_dir}")


def _play_schedule(
    games: Iterable[tuple[int, ScheduledMatch]],
    names: tuple[str, ...],
    seed: int,
    total_matches: int,
    print_rounds: bool,
    round_log: TextIO | None,
    match_log: TextIO,
) -> Iterator[dict]:
    for game, match in games:
        first, second = match.entrants
        seated_names = [names[first - 1], names[second - 1]]
        agents = [
            _make_agent(name, agent_seed) for name, agent_seed in zip(seated_names, match.agent_seeds)
        ]
        on_round = None
        if print_rounds or round_log is not None:
            on_round = partial(
                _write_round,
                game=game,
                agent_names=seated_names,
                print_rounds=print_rounds,
                round_log=round_log,
                match_id=match.match_id,
            )
        result = play_match(agents, seed=match.dice_seed, on_round=on_round)
        left, right = (card.total for card in result.scorecards)
        record = match.record(names, seed, (left, right))
        print(json.dumps(record), file=match_log, flush=True)
        print(
            f"Match {match.match_id} ({game}/{total_matches}): "
            f"{seated_names[0]} #{first} {left}, {seated_names[1]} #{second} {right}",
            flush=True,
        )
        yield record


def _array_command(command: str, argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog=f"python scripts/tournament.py {command}")
    if command == "array-plan":
        parser.add_argument("--agents", nargs="+", choices=AGENT_NAMES, default=list(DEFAULT_AGENT_NAMES))
        parser.add_argument("--games", type=int, default=1, help="Games per pairing.")
        parser.add_argument("--seed", type=int, help="Seed for the entire tournament.")
        parser.add_argument("--tasks", type=int, required=True, help="Number of array tasks.")
        parser.add_argument("--output-dir", type=Path, required=True, help="New directory for this run.")
    else:
        parser.add_argument("manifest", type=Path, help="Schedule written by array-plan.")
        if command == "array-worker":
            parser.add_argument("--task-id", type=int, required=True, help="Zero-based array task ID.")
            parser.add_argument("--print-rounds", action="store_true", help="Print rounds to stdout.")
            parser.add_argument("--log-rounds", action="store_true", help="Save per-task rounds as JSONL.")
    args = parser.parse_args(argv)

    try:
        if command == "array-plan":
            seed = args.seed if args.seed is not None else randbits(64)
            plan = ArrayPlan.create(tuple(args.agents), args.games, seed, args.tasks)
            manifest = plan.write(args.output_dir)
            print(f"Scheduled {len(plan.schedule)} matches at seed {seed}: {manifest}")
            print(f"Slurm array range: 0-{plan.tasks - 1}")
        elif command == "array-worker":
            plan = ArrayPlan.read(args.manifest, AGENT_NAMES)
            _run_array_worker(plan, args)
        else:
            plan = ArrayPlan.read(args.manifest, AGENT_NAMES)
            directory = args.manifest.parent
            records = merge_records(plan, directory)
            logged_rounds = merge_round_logs(plan, directory, records)
            with atomic_text(directory / "matches.jsonl") as file:
                for record in records:
                    print(json.dumps(record), file=file)
            with atomic_text(directory / "standings.csv") as file:
                write_standings(file, plan.names, records)
            print(f"Merged {len(records)} matches from {plan.tasks} tasks into {directory}")
            if logged_rounds:
                print(f"Merged {logged_rounds} rounds into {directory / 'rounds.jsonl'}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


def _run_array_worker(plan: ArrayPlan, args: argparse.Namespace) -> None:
    games = plan.shard(args.task_id)
    path = shard_path(args.manifest.parent, args.task_id)
    round_path = round_shard_path(args.manifest.parent, args.task_id)
    if path.exists() and (not args.log_rounds or round_path.exists()):
        print(f"Task {args.task_id} already has a completed result file: {path}")
        return
    with ExitStack() as stack:
        match_log = stack.enter_context(atomic_text(path))
        round_log = None
        if args.log_rounds:
            round_log = stack.enter_context(atomic_text(round_path))
        for _ in _play_schedule(
            games, plan.names, plan.seed, len(plan.schedule), args.print_rounds, round_log, match_log
        ):
            pass
    print(f"Saved completed task {args.task_id}: {path}")


def _write_round(
    completed: CompletedRound,
    *,
    game: int,
    agent_names: list[str],
    print_rounds: bool,
    round_log: TextIO | None,
    match_id: str | None = None,
) -> None:
    if round_log is not None:
        record = {
            "game": game,
            "round": completed.round_number,
            "scores": [
                {"agent": agent_names[score.seat], **asdict(score)} for score in completed.scores
            ],
        }
        if match_id is not None:
            record["match_id"] = match_id
        print(json.dumps(record), file=round_log, flush=True)

    if print_rounds:
        label = f"Game {game}" if match_id is None else f"Match {match_id}"
        lines = [f"{label}, round {completed.round_number}"]
        for score in completed.scores:
            lines.append(
                f"  seat {score.seat} ({agent_names[score.seat]}): "
                f"{score.category} +{score.points} (total {score.total})"
            )
        print("\n".join(lines), flush=True)


if __name__ == "__main__":
    main()

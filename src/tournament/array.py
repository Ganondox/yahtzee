"""Persist tournament schedules and validate results from Slurm array tasks."""

import json
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Iterator, TextIO

from .match import CATEGORIES
from .tournament import ScheduledMatch, schedule_matches


@dataclass(frozen=True)
class ArrayPlan:
    names: tuple[str, ...]
    games: int
    seed: int
    tasks: int
    schedule: tuple[ScheduledMatch, ...]

    @classmethod
    def create(cls, names: tuple[str, ...], games: int, seed: int, tasks: int) -> "ArrayPlan":
        schedule = schedule_matches(len(names), games, seed)
        if not 1 <= tasks <= len(schedule):
            raise ValueError(f"--tasks must be between 1 and {len(schedule)} for this schedule")
        return cls(names, games, seed, tasks, schedule)

    def manifest(self) -> dict:
        return {
            "version": 1,
            "agents": list(self.names),
            "games_per_pair": self.games,
            "seed": self.seed,
            "tasks": self.tasks,
            "matches": [
                {
                    "match_id": match.match_id,
                    "entrants": list(match.entrants),
                    "dice_seed": match.dice_seed,
                    "agent_seeds": list(match.agent_seeds),
                }
                for match in self.schedule
            ],
        }

    def write(self, directory: Path) -> Path:
        """Create a new tournament directory and save its manifest."""
        directory.mkdir(parents=True)
        (directory / "shards").mkdir()
        manifest = directory / "manifest.json"
        with atomic_text(manifest) as file:
            json.dump(self.manifest(), file, indent=2)
            file.write("\n")
        return manifest

    @classmethod
    def read(cls, path: Path, agent_names: tuple[str, ...]) -> "ArrayPlan":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError("Unsupported tournament manifest version")
        names = data.get("agents")
        if not isinstance(names, list) or any(name not in agent_names for name in names):
            raise ValueError("Invalid agent list in tournament manifest")
        games, seed, tasks = (data.get(key) for key in ("games_per_pair", "seed", "tasks"))
        if any(type(value) is not int for value in (games, seed, tasks)):
            raise ValueError("Invalid game count, seed, or task count in tournament manifest")
        rows = data.get("matches")
        count = len(names)
        expected_count = count * (count - 1) // 2 * games
        if (not isinstance(rows, list) or len(rows) != expected_count
                or count < 2 or games < 1 or not 1 <= tasks <= expected_count):
            raise ValueError("Invalid match or task count in tournament manifest")
        schedule = []
        ids = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Invalid match in tournament manifest")
            match_id = row.get("match_id")
            entrants = row.get("entrants")
            dice_seed = row.get("dice_seed")
            agent_seeds = row.get("agent_seeds")
            if (
                not isinstance(match_id, str) or not match_id or match_id in ids
                or not isinstance(entrants, list) or len(entrants) != 2
                or any(type(entrant) is not int or not 1 <= entrant <= count for entrant in entrants)
                or entrants[0] == entrants[1] or type(dice_seed) is not int
                or not isinstance(agent_seeds, list) or len(agent_seeds) != 2
                or any(type(value) is not int for value in agent_seeds)
            ):
                raise ValueError(f"Invalid or duplicate match in tournament manifest: {match_id!r}")
            ids.add(match_id)
            schedule.append(ScheduledMatch(match_id, tuple(entrants), dice_seed, tuple(agent_seeds)))
        return cls(tuple(names), games, seed, tasks, tuple(schedule))

    def shard(self, task: int) -> Iterator[tuple[int, ScheduledMatch]]:
        if not 0 <= task < self.tasks:
            raise ValueError(f"Task ID must be between 0 and {self.tasks - 1}")
        return (
            (index + 1, self.schedule[index])
            for index in range(task, len(self.schedule), self.tasks)
        )


def shard_path(directory: Path, task: int) -> Path:
    return directory / "shards" / f"task-{task}.jsonl"


def round_shard_path(directory: Path, task: int) -> Path:
    return directory / "shards" / f"rounds-{task}.jsonl"


@contextmanager
def atomic_text(path: Path) -> Iterator[TextIO]:
    """Publish a complete file with a rename on the same filesystem."""
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
    ) as file:
        temporary = Path(file.name)
        try:
            yield file
            file.close()
            temporary.replace(path)
        finally:
            file.close()
            temporary.unlink(missing_ok=True)


def merge_records(plan: ArrayPlan, directory: Path) -> list[dict]:
    expected_paths = [shard_path(directory, task) for task in range(plan.tasks)]
    missing_paths = [path.name for path in expected_paths if not path.is_file()]
    if missing_paths:
        raise ValueError("Missing task files: " + ", ".join(missing_paths))
    unexpected = set((directory / "shards").glob("task-*.jsonl")) - set(expected_paths)
    if unexpected:
        raise ValueError("Unexpected task files: " + ", ".join(sorted(p.name for p in unexpected)))

    records = {}
    for task, path in enumerate(expected_paths):
        expected = {match.match_id: match for _, match in plan.shard(task)}
        with path.open(encoding="utf-8") as file:
            for line_number, line in enumerate(file, start=1):
                try:
                    record = json.loads(line)
                    match_id = record["match_id"]
                    if not isinstance(match_id, str):
                        raise ValueError("Invalid match ID")
                    if match_id in records:
                        raise ValueError(f"Duplicate match ID {match_id}")
                    match = expected.get(match_id)
                    if match is None:
                        raise ValueError(f"Match ID {match_id} is not assigned to task {task}")
                    left, right = (seat["score"] for seat in record["seats"])
                    if any(type(score) is not int or score < 0 for score in (left, right)):
                        raise ValueError(f"Invalid score for match {match_id}")
                    if record != match.record(plan.names, plan.seed, (left, right)):
                        raise ValueError(f"Result metadata differs from the schedule for {match_id}")
                    records[match_id] = record
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError(f"{path.name}:{line_number}: {exc}") from exc

    missing_matches = [match.match_id for match in plan.schedule if match.match_id not in records]
    if missing_matches:
        raise ValueError("Missing match IDs: " + ", ".join(missing_matches))
    return [records[match.match_id] for match in plan.schedule]


def merge_round_logs(plan: ArrayPlan, directory: Path, records: list[dict]) -> int:
    paths = [round_shard_path(directory, task) for task in range(plan.tasks)]
    missing = [path.name for path in paths if not path.is_file()]
    if len(missing) == len(paths):
        return 0
    if missing:
        raise ValueError("Missing round logs: " + ", ".join(missing))

    categories = set(CATEGORIES)
    count = 0
    with atomic_text(directory / "rounds.jsonl") as output:
        for task, path in enumerate(paths):
            with path.open(encoding="utf-8") as source:
                for game, match in plan.shard(task):
                    totals = [0, 0]
                    filled = [set(), set()]
                    seats = records[game - 1]["seats"]
                    for round_number in range(1, len(CATEGORIES) + 1):
                        try:
                            row = json.loads(next(source))
                            if (row["game"], row["match_id"], row["round"]) != (
                                game, match.match_id, round_number
                            ):
                                raise ValueError("Round does not match the saved schedule")
                            left, right = row["scores"]
                            for seat, score in enumerate((left, right)):
                                category = score["category"]
                                points = score["points"]
                                if (
                                    score["seat"] != seat or score["agent"] != seats[seat]["agent"]
                                    or category not in categories or category in filled[seat]
                                    or type(points) is not int or points < 0
                                ):
                                    raise ValueError(f"Invalid score for seat {seat}")
                                filled[seat].add(category)
                                totals[seat] += points
                                if totals[seat] != score["total"]:
                                    raise ValueError(f"Incorrect running total for seat {seat}")
                        except (StopIteration, KeyError, TypeError, ValueError) as exc:
                            detail = "Missing round record" if isinstance(exc, StopIteration) else str(exc)
                            raise ValueError(
                                f"{path.name}, match {match.match_id}, round {round_number}: {detail}"
                            ) from exc
                        print(json.dumps(row), file=output)
                        count += 1
                    if totals != [seat["score"] for seat in seats]:
                        raise ValueError(f"{path.name}: final round totals differ for match {match.match_id}")
                if next(source, None) is not None:
                    raise ValueError(f"{path.name}: unexpected extra round records")
    return count

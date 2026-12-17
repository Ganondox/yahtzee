"""Automated matches using the existing Yahtzee scoring rules."""

from .match import (
    CATEGORIES,
    Action,
    Agent,
    CompletedRound,
    MatchResult,
    Observation,
    OpponentScorecard,
    RoundScore,
    Scorecard,
    play_match,
)

__all__ = [
    "CATEGORIES",
    "Action",
    "Agent",
    "CompletedRound",
    "MatchResult",
    "Observation",
    "OpponentScorecard",
    "RoundScore",
    "Scorecard",
    "play_match",
]

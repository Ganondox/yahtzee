"""Starter agents for automated matches."""

from __future__ import annotations

from random import Random
from typing import TYPE_CHECKING

from engine.dice import dice_to_state
from engine.payoffs import compute_payoff

if TYPE_CHECKING:
    from tournament.match import Action, Observation

DEFAULT_AGENT_NAMES = ("random", "solver")
AGENT_NAMES = (*DEFAULT_AGENT_NAMES, "random-greedy")


class RandomLegalAgent:
    """Choose uniformly among the legal scoring and reroll actions."""

    def __init__(self, *, seed: int | None = None):
        self._rng = Random(seed)

    def choose_action(self, observation: Observation) -> Action:
        return self._rng.choice(observation.legal_actions)


class RandomGreedyAgent:
    """Randomize rerolls, then score the highest-value available category."""

    def __init__(self, *, seed: int | None = None):
        self._rng = Random(seed)
        self._rerolls_remaining = 0

    def choose_action(self, observation: Observation) -> Action:
        if observation.roll_number == 1:
            self._rerolls_remaining = self._rng.randrange(3)

        if self._rerolls_remaining > 0 and observation.roll_number < 3:
            # Sample uniformly from nonempty subsets of the five physical dice.
            mask = self._rng.randrange(1, 1 << len(observation.dice))
            self._rerolls_remaining -= 1
            return dice_to_state(
                die for index, die in enumerate(observation.dice) if mask & (1 << index)
            )

        counts = dice_to_state(observation.dice)
        categories = (action for action in observation.legal_actions if isinstance(action, int))
        # Break equal-score ties by the scorecard's category order.
        return max(categories, key=lambda category: (compute_payoff(category, counts), -category))


class SolverAgent:
    """Use the existing single-player solver to maximize expected score."""

    def __init__(self):
        from .game_player import OptimalPlayer

        self._player = OptimalPlayer()
        self._game_state: tuple[bool, ...] | None = None

    def choose_action(self, observation: Observation) -> Action:
        game_state = tuple(score is not None for score in observation.scorecard.scores)
        if game_state != self._game_state:
            self._player.set_game_state(game_state)
            self._game_state = game_state

        dice_state = dice_to_state(observation.dice)
        self._player.set_turn_state((observation.roll_number, dice_state))
        return self._player.get_action()


class MaxWinRateAgent:
    """Choose the action that maximizes the win rate against one opponent"""

    def __init__(self, opponent: str):
        self.opponent = opponent
        self.game_state: tuple[bool, ...] | None = None
        self.player = OptimalPlayer()

    def choose_action(self, observation: Observation) -> Action:
        game_state = tuple(score is not None for score in observation.scorecard.scores)
        if game_state != self.game_state:
            self.game_state = game_state
            self.player.set_game_state(game_state)


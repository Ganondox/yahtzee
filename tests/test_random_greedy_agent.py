"""Check greedy scoring on the initial roll without any rerolls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents import RandomGreedyAgent, RandomLegalAgent
from engine.dice import dice_to_state
from engine.iterators import dice_substate_iter
from engine.payoffs import compute_payoff
from tournament import CATEGORIES, Observation, Scorecard, play_match
from tournament.__main__ import _make_agent


def observation(dice, *, roll=1, round_number=1, available=tuple(range(len(CATEGORIES)))):
    scores = tuple(None if index in available else 0 for index in range(len(CATEGORIES)))
    legal = available
    if roll < 3:
        legal += tuple(action for action in dice_substate_iter(dice_to_state(dice)) if any(action))
    return Observation(round_number, roll, dice, Scorecard(scores), legal)


class RandomGreedyAgentTests(unittest.TestCase):
    def test_scores_initial_roll_even_when_rerolls_are_available(self):
        agent = RandomGreedyAgent()
        for dice, category in (
            ((6, 6, 6, 6, 6), 11),  # Yahtzee.
            ((1, 2, 3, 4, 6), 9),   # Small straight.
            ((1, 1, 1, 2, 2), 8),   # Full house.
            ((1, 1, 2, 4, 6), 12),  # Chance, even on a weak initial roll.
        ):
            with self.subTest(dice=dice):
                turn = observation(dice)
                self.assertTrue(any(isinstance(action, tuple) for action in turn.legal_actions))
                action = agent.choose_action(turn)
                self.assertIsInstance(action, int)
                self.assertEqual(action, category)

    def test_greedy_scoring_excludes_filled_categories_and_breaks_ties_by_order(self):
        agent = RandomGreedyAgent()
        full_house = observation((2, 2, 3, 3, 3))
        self.assertEqual(agent.choose_action(full_house), 8)
        full_house_used = observation((2, 2, 3, 3, 3), available=(6, 12))
        self.assertEqual(agent.choose_action(full_house_used), 6)
        all_zero = observation((1, 1, 1, 1, 1), available=(5, 10))
        self.assertEqual(agent.choose_action(all_zero), 5)

    def test_complete_matches_are_reproducible_and_every_scoring_move_is_greedy(self):
        class ObservedAgent(RandomGreedyAgent):
            def __init__(self):
                super().__init__()
                self.decisions = []

            def choose_action(self, turn):
                action = super().choose_action(turn)
                self.decisions.append((turn, action))
                return action

        def play():
            agent = ObservedAgent()
            result = play_match([agent, RandomLegalAgent(seed=7)], seed=42)
            return result, agent.decisions

        result, decisions = play()
        self.assertEqual((result, decisions), play())
        scored_rounds = []
        self.assertEqual(len(decisions), 13)
        for turn, action in decisions:
            self.assertEqual(turn.roll_number, 1)
            self.assertIsInstance(action, int)
            self.assertIn(action, turn.legal_actions)
            counts = dice_to_state(turn.dice)
            best = max(compute_payoff(index, counts) for index in turn.legal_actions if isinstance(index, int))
            self.assertEqual(compute_payoff(action, counts), best)
            scored_rounds.append(turn.round_number)
        self.assertEqual(scored_rounds, list(range(1, 14)))
        self.assertTrue(all(score is not None for score in result.scorecards[0].scores))

    def test_cli_factory_builds_the_new_agent(self):
        self.assertIsInstance(_make_agent("random-greedy", 42), RandomGreedyAgent)


if __name__ == "__main__":
    unittest.main()

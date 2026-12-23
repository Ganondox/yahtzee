"""Check random reroll plans and greedy scoring independently of dice luck."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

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
    def test_plans_zero_one_or_two_rerolls_then_scores_current_dice(self):
        turns = (
            observation((6, 6, 6, 6, 6)),
            observation((1, 2, 3, 4, 6), roll=2),
            observation((1, 1, 1, 2, 2), roll=3),
        )
        expected_categories = (11, 9, 8)  # Yahtzee, small straight, full house.
        for rerolls in range(3):
            with self.subTest(rerolls=rerolls):
                agent = RandomGreedyAgent()
                agent._rng = Mock()
                agent._rng.randrange.side_effect = [rerolls, *([1] * rerolls)]
                for index in range(rerolls):
                    action = agent.choose_action(turns[index])
                    self.assertIsInstance(action, tuple)
                    self.assertIn(action, turns[index].legal_actions)
                self.assertEqual(agent.choose_action(turns[rerolls]), expected_categories[rerolls])
                self.assertEqual(agent._rng.randrange.call_count, 1 + rerolls)

    def test_reroll_plan_resets_for_the_next_turn(self):
        agent = RandomGreedyAgent()
        agent._rng = Mock()
        agent._rng.randrange.side_effect = [0, 2, 1, 31]
        dice = (1, 2, 3, 4, 6)
        self.assertIsInstance(agent.choose_action(observation(dice)), int)
        self.assertIsInstance(agent.choose_action(observation(dice, round_number=2)), tuple)
        self.assertIsInstance(agent.choose_action(observation(dice, roll=2, round_number=2)), tuple)
        self.assertIsInstance(agent.choose_action(observation(dice, roll=3, round_number=2)), int)

    def test_each_nonempty_physical_dice_subset_is_legal_including_duplicates(self):
        dice = (1, 1, 2, 3, 3)
        turn = observation(dice)
        for mask in range(1, 32):
            with self.subTest(mask=mask):
                agent = RandomGreedyAgent()
                agent._rng = Mock()
                agent._rng.randrange.side_effect = [1, mask]
                action = agent.choose_action(turn)
                self.assertIn(action, turn.legal_actions)
                self.assertEqual(sum(action), mask.bit_count())
                if mask == 21:  # Positions 0, 2, and 4: one 1, one 2, one 3.
                    self.assertEqual(action, (1, 1, 1, 0, 0, 0))

    def test_greedy_scoring_excludes_filled_categories_and_breaks_ties_by_order(self):
        agent = RandomGreedyAgent()
        full_house = observation((2, 2, 3, 3, 3), roll=3)
        self.assertEqual(agent.choose_action(full_house), 8)
        full_house_used = observation((2, 2, 3, 3, 3), roll=3, available=(6, 12))
        self.assertEqual(agent.choose_action(full_house_used), 6)
        all_zero = observation((1, 1, 1, 1, 1), roll=3, available=(5, 10))
        self.assertEqual(agent.choose_action(all_zero), 5)

    def test_complete_matches_are_reproducible_and_every_scoring_move_is_greedy(self):
        class ObservedAgent(RandomGreedyAgent):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.decisions = []

            def choose_action(self, turn):
                action = super().choose_action(turn)
                self.decisions.append((turn, action))
                return action

        def play():
            agent = ObservedAgent(seed=13)
            result = play_match([agent, RandomLegalAgent(seed=7)], seed=42)
            return result, agent.decisions

        result, decisions = play()
        self.assertEqual((result, decisions), play())
        scored_rounds = []
        reroll_counts = []
        for turn, action in decisions:
            self.assertIn(action, turn.legal_actions)
            if isinstance(action, int):
                counts = dice_to_state(turn.dice)
                best = max(compute_payoff(index, counts) for index in turn.legal_actions if isinstance(index, int))
                self.assertEqual(compute_payoff(action, counts), best)
                scored_rounds.append(turn.round_number)
                reroll_counts.append(turn.roll_number - 1)
        self.assertEqual(scored_rounds, list(range(1, 14)))
        self.assertTrue(all(count in (0, 1, 2) for count in reroll_counts))
        self.assertTrue(all(score is not None for score in result.scorecards[0].scores))

    def test_cli_factory_builds_the_new_agent(self):
        self.assertIsInstance(_make_agent("random-greedy", 42), RandomGreedyAgent)


if __name__ == "__main__":
    unittest.main()


from yahtzee.dice import subtract_dice_states
from yahtzee.solve import solve_turn

import pickle as pkl
from pathlib import Path


# Get precomputed game state values
PRECOMP_PATH = Path(__file__).with_name("game_state_values.pkl")
with PRECOMP_PATH.open("rb") as precomp_file:
    PRECOMP_STATE_VALUES = pkl.load(precomp_file)


class OptimalPlayer:

    def __init__(self, game_state_values=PRECOMP_STATE_VALUES):

        self.game_state_values = game_state_values
        self.current_game_state = tuple([False]*13)
        self.current_turn_state = (0,None)
        self.turn_policy = {}
        self.history = []


    def set_game_state(self, game_state):
        self.current_game_state = game_state    
        
        policy, values = solve_turn(self.current_game_state,
                                    self.game_state_values)
        self.turn_policy = policy
        self.turn_values = values
        
    def set_turn_state(self, turn_state):
        self.current_turn_state = turn_state

    def get_action(self):
        roll = self.current_turn_state[0]
        if roll > 0:
            action = self.turn_policy[self.current_turn_state]
        else:
            action = (0,0,0,0,0,0)

        if isinstance(action,tuple):
            action = subtract_dice_states(self.current_turn_state[1], 
                                               action)
        
        return action


    def get_value(self):
        roll = self.current_turn_state[0]
        if roll > 0:
            value = self.turn_values[self.current_turn_state]
        else:
            value = self.game_state_values[self.current_game_state]
        return value
        


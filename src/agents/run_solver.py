
import pickle as pkl
from pathlib import Path

from .solve import solve_game


if __name__=="__main__":

    game_state_values = solve_game()

    with Path(__file__).with_name("game_state_values.pkl").open("wb") as file:
        pkl.dump(game_state_values, file)


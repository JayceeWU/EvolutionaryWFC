"""Single-generation Maze and Zelda evaluation for EWFC search algorithms."""
from .maze import PATH_TARGET, MazeEvaluation, MazeScore, evaluate_maze, score_maze
from .zelda import ZeldaEvaluation, ZeldaScore, evaluate_zelda, score_zelda

__all__ = ["PATH_TARGET", "MazeEvaluation", "MazeScore", "ZeldaEvaluation", "ZeldaScore", "evaluate_maze",
           "evaluate_zelda", "score_maze", "score_zelda"]

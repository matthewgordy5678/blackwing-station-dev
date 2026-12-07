import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))     # works when started from any folder
import agent_board
agent_board.window().mainloop()

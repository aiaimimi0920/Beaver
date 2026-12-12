"""Run the direct-arc fit through the existing exact Blender replay."""
from pathlib import Path
import runpy
import sys
here=Path(__file__).resolve().parent
sys.path[:0]=[str(here),str(here.parent)]
import jaw_only_ownership as jaw
from jaw_direct_arc import solve_direct_arc
jaw.solve_station_offsets=solve_direct_arc
runpy.run_path(str(here/"replay_jaw_only_ownership.py"),run_name="__main__")

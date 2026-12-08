"""python -m core.retention            → rewrite ui/retention/scenes.json
python -m core.retention SCENE OUT.mp4 [seconds] [seed]   → render one scene"""
import sys

from . import engine

if len(sys.argv) >= 3:
    secs = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    print(engine.render(sys.argv[1], None, seed, secs, sys.argv[2]))
else:
    print(engine.export_scenes_json())

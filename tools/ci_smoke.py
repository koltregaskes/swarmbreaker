"""CI boot check: the game must draw every smoke frame and every shipped sound must decode."""

import os
import sys
import tempfile
from pathlib import Path

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SWARMBREAKER_HEADLESS_SMOKE_TEST"] = "1"
# A scratch save folder, so a local run never writes into a player's profile.
SCRATCH = tempfile.mkdtemp(prefix="swarmbreaker-smoke-")
for name in ("HOME", "USERPROFILE", "LOCALAPPDATA", "XDG_DATA_HOME"):
    os.environ[name] = SCRATCH

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import main  # noqa: E402

frames = 0
render = main.Game.render


def counting_render(game):
    global frames
    render(game)
    frames += 1


main.Game.render = counting_render
if not main.DATA_DIR.startswith(SCRATCH):
    sys.exit(f"smoke: save folder is not the scratch one: {main.DATA_DIR}")
main.main()
if frames != main.SMOKE_TEST_FRAME_LIMIT:
    sys.exit(f"smoke: drew {frames} of {main.SMOKE_TEST_FRAME_LIMIT} frames")

# The game swaps an unreadable sound for silence, so decode each one directly.
main.pygame.mixer.init()
sounds = sorted(path for path in (REPO_ROOT / "assets").rglob("*") if path.suffix in (".wav", ".ogg"))
broken = []
for path in sounds:
    try:
        main.pygame.mixer.Sound(str(path))
    except main.pygame.error as error:
        broken.append(f"{path.relative_to(REPO_ROOT)}: {error}")
if broken or not sounds:
    sys.exit("smoke: unreadable or missing sounds\n" + "\n".join(broken))
print(f"ok - drew {frames} frames and decoded {len(sounds)} sounds")

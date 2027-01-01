"""Convert zero-based frame numbers to 24 fps timecode."""

import ocotillo

_clock = ocotillo.load(source="(import (frameclock))")


def timecode(frames: int) -> str:
    return str(_clock["timecode"](frames))

"""Conservative scheduler for reviewed H05 shots. Inputs are annotated intents."""


def schedule(utterances):
    candidates = {
        "explain": ("G00", 23),
        "commit": ("G01", 15),
        "surprise": ("G03", 31),
    }
    last_start = -999
    last_clip = None
    for start, frames, intent in utterances:
        clip, lead = candidates.get(intent, (None, 0))
        if (
            clip is None
            or start - last_start < 180
            or frames < lead + 10
            or clip == last_clip
        ):
            yield None
            continue
        yield clip
        last_start, last_clip = start, clip

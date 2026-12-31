"""Animate up to three parts from the kick, bass and hat energy of a WAV file.

This estimates frequency bands, not isolated instruments. The GLB stores motion
and reusable envelopes only. Play the original WAV separately from time zero.
"""

import json
import struct
import warnings
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import recipe
from art_scene import add_options, run
from motion import choose_parts, translate
from studio import check_wav

DEFAULTS = dict(
    wav="", kick="", bass="", hats="", kick_mm=4.0, bass_mm=3.0, hats_mm=2.0, fps=30, name=""
)
NOTES = dict(
    wav="Recording that drives the movement",
    kick="Part that follows the kick, by name",
    bass="Part that follows the bass, by name",
    hats="Part that follows the hats, by name",
    kick_mm="Largest upward travel for the kick. Negative moves down",
    bass_mm="Largest upward travel for the bass. Negative moves down",
    hats_mm="Largest upward travel for the hats. Negative moves down",
    fps="Keyframes per second, 1 to 120",
    name="Clip name",
)
BANDS = {"kick": (28, 95), "bass": (95, 280), "hats": (3000, 14000)}


def clock(duration, fps):
    if not isinstance(fps, int) or not 1 <= fps <= 120 or not 0 < duration <= 600:
        raise ValueError("Use 1..120 fps and a WAV lasting up to 600 seconds")
    # Keep key times on the frame grid. End exactly at the WAV duration, even
    # if only part of the last frame is present. glTF stores float32 seconds.
    keys = np.arange(int(np.ceil(duration * fps))) / fps
    return np.unique(np.append(keys, duration).astype("<f4")).astype(float)


def read_audio(path):
    try:
        check_wav(path)
        with warnings.catch_warnings():
            warnings.filterwarnings("error", r"Reached EOF prematurely", wavfile.WavFileWarning)
            rate, samples = wavfile.read(path)
    except (
        EOFError,
        struct.error,
        wavfile.WavFileWarning,
        ZeroDivisionError,
        UnboundLocalError,
        TypeError,
    ) as exc:
        raise ValueError("Invalid or truncated WAV file") from exc
    if not 8000 <= rate <= 384000 or not len(samples) or len(samples) > rate * 600:
        raise ValueError("Supply a nonempty WAV at 8..384 kHz, up to 600 seconds")
    if not np.isfinite(samples).all():
        raise ValueError("Invalid WAV samples")
    if samples.ndim == 1:
        samples = samples[:, None]
    return rate, samples


def analyse(path, fps):
    """Centered spectral windows keep keys synchronized even for opposite-phase stereo."""
    rate, samples = read_audio(path)
    duration = len(samples) / rate
    times = clock(duration, fps)
    half = rate // 20
    window = np.hanning(half * 2)[:, None]
    freq = np.fft.rfftfreq(len(window), 1 / rate)
    selectors = [(freq >= lo) & (freq < hi) for lo, hi in BANDS.values()]
    levels = np.empty((len(times), len(selectors)))
    for j, at in enumerate(np.rint(times * rate).astype(int)):
        lo, hi = max(at - half, 0), min(at + half, len(samples))
        x = samples[lo:hi].astype(float)
        if samples.dtype == np.uint8:
            x -= 128
        spectrum = np.fft.rfft(x * window[lo - at + half : hi - at + half], n=len(window), axis=0)
        power = np.sum(np.abs(spectrum) ** 2, axis=1)
        levels[j] = [np.sqrt(power[select].sum()) for select in selectors]
    floor = levels.max() * 0.01
    result = dict(duration=duration, fps=fps)
    for name, band in zip(BANDS, levels.T):
        if name == "kick":
            # Remove sustained low notes. Retain rising energy and a short decay.
            delay = max(1, round(fps * 0.065))
            band = np.maximum(0, band - np.pad(band, (delay, 0))[: len(band)])
            release = np.exp(-1 / (fps * 0.075))
            for j in range(1, len(band)):
                band[j] = max(band[j], band[j - 1] * release)
        values = np.maximum(0, band - floor)
        if values.max() > 0:
            values /= values.max()
        result[name] = values.round(6).tolist()
    return result


def apply(doc, data, settings):
    """Map --kick, --bass and --hats to distinct node names. Use one or more.
    Travel is in signed world +Y millimeters. The WAV (8..384 kHz, up to 600 s)
    supplies movement envelopes. For sound, play the original WAV from time zero.
    """
    s = {**DEFAULTS, **settings}
    selected = [band for band in BANDS if s[band]]
    if not selected:
        raise ValueError("Name at least one part with --kick, --bass or --hats")
    ids = choose_parts(doc, [s[b] for b in selected])
    if not all(isinstance(s[b + "_mm"], (int, float)) and abs(s[b + "_mm"]) <= 1e6 for b in BANDS):
        raise ValueError("Use finite travel in millimeters, within ±1,000,000")
    analysis = s.get("analysis")
    if s["wav"] and analysis is None:
        analysis = analyse(Path(s["wav"]), s["fps"])
    elif s["wav"] or not isinstance(analysis, dict):
        raise ValueError("Supply a WAV once, or replay a recipe with stored envelopes")
    duration = analysis.get("duration")
    if not isinstance(duration, (float, int)):
        raise ValueError("Invalid envelope duration")
    source = clock(duration, analysis.get("fps"))
    times = clock(duration, s["fps"])
    curves = {}
    for band in BANDS:
        raw = analysis.get(band)
        if (
            not isinstance(raw, list)
            or len(raw) != len(source)
            or not all(isinstance(x, (int, float)) and 0 <= x <= 1 for x in raw)
        ):
            raise ValueError(f"Invalid {band} envelope")
        curves[band] = np.interp(times, source, raw)
    clip = dict(name=s["name"] or "Audio motion", channels=[], samplers=[])
    for band, i in zip(selected, ids):
        shift = np.array([0.0, s[band + "_mm"] / 1000, 0.0])
        translate(doc, data, clip, i, times, curves[band][:, None] * shift)
    doc.setdefault("animations", []).append(clip)
    settings.update(wav="", analysis=analysis)


def pack(analysis):
    """Write envelopes the same way every time, so that they can be compared."""
    return json.dumps(analysis, sort_keys=True).encode()


def listen(settings):
    """Analyse the recording, or load the envelopes that remake.py found in a GLB."""
    if not settings["wav"]:
        raise ValueError("Supply a recording with --wav")
    path, settings["wav"] = Path(settings["wav"]), ""
    with path.open("rb") as f:
        stored = f.read(1) == b"{"  # A WAV file starts with an R.
    analysis = json.loads(path.read_bytes()) if stored else analyse(path, settings["fps"])
    settings["analysis"] = analysis
    return dict(wav={**recipe.note(path, pack(analysis)), "envelopes": analysis})


def uses(s):
    active = [band for band in BANDS if s[band]]
    return [*active, *(band + "_mm" for band in active), "fps", "name"]


def options(p):
    add_options(p, DEFAULTS, NOTES)


def main(argv=None):
    run("audio_motion", options, apply, uses, argv, listen)


if __name__ == "__main__":
    main()

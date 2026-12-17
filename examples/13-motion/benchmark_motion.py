"""Compare motion backends on identical synthetic padded RGBA frames."""

import argparse
import json
import random
import sys
import time

from art_mirror.capture import PixelFormat, VideoFrame
from art_mirror.motion import load_backend


def make_frames():
    width, height, pitch = 320, 240, 320 * 4 + 12
    rng = random.Random(42)
    data = rng.randbytes(pitch * height)
    changed = bytearray(data)
    for y in range(50, 170):
        for x in range(90, 220):
            i = y * pitch + x * 4
            changed[i:i + 3] = bytes(255 - value for value in changed[i:i + 3])
    return (VideoFrame(width, height, PixelFormat.RGBA32, pitch, data, 0),
            VideoFrame(width, height, PixelFormat.RGBA32, pitch, bytes(changed), 1))


def verify_and_measure(backend, width, height, frames, iterations):
    sample, compare, version = load_backend(backend)
    oracle_sample, oracle_compare, _ = load_backend("python")
    expected = [oracle_sample(frame, width, height) for frame in frames]
    reference = oracle_compare(*expected, width, height, threshold=20)
    actual = [sample(frame, width, height) for frame in frames]
    if actual != expected or compare(*actual, width, height, threshold=20) != reference:
        raise RuntimeError(f"Backend parity failed: {backend} {width}x{height}")

    # Warm up once; alternate the same two frames without retaining frame history.
    previous = actual[0]
    sampling = comparison = 0.0
    peak = 0.0
    for i in range(iterations):
        started = time.perf_counter()
        current = sample(frames[(i + 1) % 2], width, height)
        sampled = time.perf_counter()
        result = compare(previous, current, width, height, threshold=20)
        completed = time.perf_counter()
        sampling += (sampled - started) * 1000
        comparison += (completed - sampled) * 1000
        peak = max(peak, (completed - started) * 1000)
        previous = current
    return {
        "backend": backend, "backend_version": version,
        "analysis_size": [width, height], "iterations": iterations,
        "luminance_and_motion_parity": True,
        "changed_percent": reference.changed_percent,
        "bounds": reference.bounds,
        "mean_sampling_ms": sampling / iterations,
        "mean_comparison_ms": comparison / iterations,
        "mean_analysis_ms": (sampling + comparison) / iterations,
        "max_analysis_ms": peak,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("python", "numpy", "both"), default="both")
    parser.add_argument("--iterations", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 1000:
        parser.error("Iterations must be 1–1000")
    backends = ("python", "numpy") if args.backend == "both" else (args.backend,)
    try:
        frames = make_frames()
        for backend in backends:
            for width, height in ((160, 120), (80, 60)):
                print(json.dumps(verify_and_measure(backend, width, height, frames,
                                                    args.iterations)), flush=True)
    except (ValueError, RuntimeError) as error:
        print(f"Motion benchmark failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

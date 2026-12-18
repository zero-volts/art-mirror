"""Isolated OpenCV runtime and synthetic foreground smoke test.

Run one backend per process so peak RSS is not affected by other models.
No SDL, camera, image files, GUI or network access is required.
"""

import argparse
import json
import platform
import resource
import sys
import time


def peak_rss_mib():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / (1024 ** 2 if sys.platform == "darwin" else 1024)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("absdiff", "mog2", "knn"),
                        required=True)
    parser.add_argument("--size", choices=("80x60", "160x120"), default="80x60")
    parser.add_argument("--iterations", type=int, default=1000)
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("--iterations must be positive")

    start = time.perf_counter()
    before = peak_rss_mib()
    try:
        import numpy as np
        numpy_rss = peak_rss_mib()
        import cv2
    except ImportError as error:
        parser.exit(1, f"Dependency unavailable: {error}\n")
    import_ms = (time.perf_counter() - start) * 1000
    imported_rss = peak_rss_mib()

    width, height = map(int, args.size.split("x"))
    empty = np.full((height, width), 80, dtype=np.uint8)
    occupied = empty.copy()
    occupied[height // 4:3 * height // 4, width // 4:3 * width // 4] = 150
    model = None
    # Zero disables OpenCV parallel regions, including macOS GCD.
    cv2.setNumThreads(0)
    cv2.ocl.setUseOpenCL(False)
    if args.backend == "mog2":
        model = cv2.createBackgroundSubtractorMOG2(detectShadows=False)
    elif args.backend == "knn":
        model = cv2.createBackgroundSubtractorKNN(detectShadows=False)
    if model is not None:
        for _ in range(64):
            model.apply(empty)

    def foreground(image):
        if model is not None:
            return model.apply(image, learningRate=0)
        return cv2.compare(cv2.absdiff(image, empty), 20, cv2.CMP_GE)

    def area(mask):
        return 100 * cv2.countNonZero(mask) / mask.size

    initial_empty = area(foreground(empty))
    first_occupied = area(foreground(occupied))
    next_empty = area(foreground(empty))
    passed = initial_empty == 0 and first_occupied == 25 and next_empty == 0

    # Synthetic operator cost only, not live capture/rendering throughput.
    start = time.perf_counter()
    cpu_start = time.process_time()
    for i in range(args.iterations):
        area(foreground(occupied if i % 2 else empty))
    cpu_ms = (time.process_time() - cpu_start) * 1000
    elapsed_ms = (time.perf_counter() - start) * 1000
    result = {
        "backend": args.backend, "platform": platform.machine(),
        "os": platform.system(), "python": platform.python_version(),
        "numpy": np.__version__, "opencv": cv2.__version__,
        "opencv_threads_requested": 0,
        "opencv_threads_reported": cv2.getNumThreads(),
        "opencv_opencl_enabled": cv2.ocl.useOpenCL(),
        "analysis_size": [width, height], "iterations": args.iterations,
        "initial_empty_percent": initial_empty,
        "first_occupied_percent": first_occupied,
        "next_empty_percent": next_empty,
        "smoke_test_passed": passed,
        "import_ms": round(import_ms, 3),
        "peak_before_import_mib": round(before, 2),
        "peak_after_numpy_import_mib": round(numpy_rss, 2),
        "peak_after_import_mib": round(imported_rss, 2),
        "peak_after_workload_mib": round(peak_rss_mib(), 2),
        "mean_wall_ms": round(elapsed_ms / args.iterations, 6),
        "mean_cpu_ms": round(cpu_ms / args.iterations, 6),
    }
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

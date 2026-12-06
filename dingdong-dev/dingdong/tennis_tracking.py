"""Track a yellow-green tennis ball with OpenCV and RDK Model Zoo ByteTrack."""

import argparse
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
import json
import math
from pathlib import Path
import sys
from threading import Thread
from time import monotonic, perf_counter_ns

import cv2
import numpy as np


MORPH_KERNEL = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))


def detect_tennis_balls(
    frame, lower_hsv, upper_hsv, min_area, min_circularity, *, hsv_buffer=None, mask_buffer=None
):
    """Return an N×5 array of original-image XYXY boxes and shape scores."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV, dst=hsv_buffer)
    mask = cv2.inRange(hsv, lower_hsv, upper_hsv, dst=mask_buffer)
    cv2.morphologyEx(mask, cv2.MORPH_OPEN, MORPH_KERNEL, dst=mask)
    cv2.morphologyEx(mask, cv2.MORPH_CLOSE, MORPH_KERNEL, dst=mask)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    max_area = frame.shape[0] * frame.shape[1] * 0.2
    detections = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if not min_area <= area <= max_area:
            continue
        x, y, width, height = cv2.boundingRect(contour)
        aspect = min(width, height) / max(width, height)
        if aspect < 0.65:
            continue
        perimeter = cv2.arcLength(contour, True)
        if perimeter <= 0:
            continue
        circularity = min(1.0, 4 * math.pi * area / perimeter**2)
        if circularity >= min_circularity:
            detections.append((x, y, x + width, y + height, circularity * aspect))
    return np.asarray(detections, dtype=np.float32).reshape(-1, 5)


def create_tracker(model_zoo, fps, track_buffer, match_thresh):
    checkout = model_zoo.resolve()
    backend = checkout / "samples/vision/bytetrack/runtime/python/tracker_backend/byte_tracker.py"
    if not backend.is_file():
        raise ValueError(f"RDK Model Zoo ByteTrack backend not found: {backend}")
    sys.path.insert(0, str(checkout))
    from samples.vision.bytetrack.runtime.python.tracker_backend.byte_tracker import BYTETracker
    from samples.vision.bytetrack.runtime.python.tracking import TrackingConfig

    config = TrackingConfig(
        track_thresh=0.45,
        frame_rate=max(1, round(fps)),
        track_buffer=track_buffer,
        match_thresh=match_thresh,
    )
    return BYTETracker(config, frame_rate=config.frame_rate)


def snapshot_track(track):
    x1, y1, x2, y2 = (float(value) for value in track.tlbr)
    return {
        "track_id": int(track.track_id),
        "bbox_xyxy": [x1, y1, x2, y2],
        "center_xy": [(x1 + x2) / 2, (y1 + y2) / 2],
        "score": float(track.score),
    }


def draw_tracks(frame, tracks):
    for track in tracks:
        x1, y1, x2, y2 = (round(value) for value in track["bbox_xyxy"])
        center = tuple(round(value) for value in track["center_xy"])
        color = (60, 255, 60)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.circle(frame, center, 3, color, -1)
        cv2.putText(
            frame, f"Tennis ball #{track['track_id']}", (x1, max(16, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA,
        )


def run(args, web=None):
    if args.input is not None and not args.input.is_file():
        raise ValueError(f"Input video not found: {args.input}")
    is_camera = args.camera is not None
    source = args.camera if is_camera else str(args.input)
    if is_camera and source.isdecimal():
        source = int(source)

    lower_hsv = np.array(args.hsv_low, dtype=np.uint8)
    upper_hsv = np.array(args.hsv_high, dtype=np.uint8)
    with ExitStack() as resources:
        backend = cv2.CAP_V4L2 if is_camera and sys.platform.startswith("linux") else cv2.CAP_ANY
        capture = cv2.VideoCapture(source, backend)
        resources.callback(capture.release)
        if not capture.isOpened():
            raise RuntimeError(f"Could not open video source: {source}")
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            fps = 30.0
        tracker = create_tracker(args.model_zoo, fps, args.track_buffer, args.match_thresh)
        records = resources.enter_context(args.records.open("w", encoding="utf-8")) if args.records else None
        writer = None
        if args.preview:
            cv2.namedWindow("Tennis ball tracking", cv2.WINDOW_NORMAL)
            resources.callback(cv2.destroyAllWindows)

        frame_count = 0
        tracked_frames = 0
        next_web_frame = 0.0
        size = None
        while args.max_frames == 0 or frame_count < args.max_frames:
            read_start_ns = perf_counter_ns()
            ok, frame = capture.read()
            read_end_ns = perf_counter_ns()
            if not ok:
                if is_camera or frame_count == 0:
                    raise RuntimeError(f"Could not read a frame from {source} after {frame_count} frames")
                break
            frame_size = frame.shape[:2]
            if size is None:
                size = frame_size
                hsv_buffer = np.empty_like(frame)
                mask_buffer = np.empty(size, dtype=np.uint8)
            elif frame_size != size:
                raise RuntimeError(
                    f"Frame {frame_count + 1} changed resolution from "
                    f"{size[1]}x{size[0]} to {frame_size[1]}x{frame_size[0]}"
                )

            detect_start_ns = perf_counter_ns()
            detections = detect_tennis_balls(
                frame, lower_hsv, upper_hsv, args.min_area, args.min_circularity,
                hsv_buffer=hsv_buffer, mask_buffer=mask_buffer,
            )
            detect_end_ns = perf_counter_ns()
            # ByteTrack can mutate its input array. Keep the original candidates in the record.
            publish_frame = web is not None and monotonic() >= next_web_frame
            candidate_boxes = detections.tolist() if records is not None or publish_frame else None
            track_start_ns = perf_counter_ns()
            # Advance ByteTrack once even on empty frames. Both sizes use original pixels.
            active_tracks = tracker.update(detections, size, size)
            track_end_ns = perf_counter_ns()
            tracks = [snapshot_track(track) for track in active_tracks]
            if args.output and writer is None:
                height, width = size
                writer = cv2.VideoWriter(str(args.output), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
                resources.callback(writer.release)
                if not writer.isOpened():
                    raise RuntimeError(f"Could not create output video: {args.output}")
            if writer is not None or args.preview or publish_frame:
                draw_tracks(frame, tracks)
            if writer is not None:
                writer.write(frame)
            frame_count += 1
            tracked_frames += bool(tracks)
            if publish_frame:
                for x1, y1, x2, y2, _score in candidate_boxes:
                    cv2.rectangle(frame, (round(x1), round(y1)), (round(x2), round(y2)), (0, 180, 255), 1)
                web.set_state(
                    f"候选球框 {len(candidate_boxes)} · 已确认轨迹 {len(tracks)}",
                    f"已处理 {frame_count} 帧，其中 {tracked_frames} 帧有确认轨迹",
                )
                web.update_frame(frame)
                next_web_frame = monotonic() + 0.15
            if records is not None:
                records.write(json.dumps({
                    "frame": frame_count,
                    "frame_size_px": [size[1], size[0]],
                    "candidates": len(candidate_boxes),
                    "candidate_boxes": candidate_boxes,
                    "tracks": tracks,
                    "timing_ms": {
                        "read": (read_end_ns - read_start_ns) / 1_000_000,
                        "detect": (detect_end_ns - detect_start_ns) / 1_000_000,
                        "track": (track_end_ns - track_start_ns) / 1_000_000,
                    },
                }) + "\n")
            if args.preview:
                cv2.imshow("Tennis ball tracking", frame)
                if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
                    break
    print(f"Processed {frame_count} frames, {tracked_frames} with confirmed tracks.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-zoo", type=Path, required=True, help="RDK Model Zoo checkout")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Input video file")
    source.add_argument("--camera", help="Camera index or device path, e.g. /dev/video0")
    parser.add_argument("--output", type=Path, help="Write an annotated MP4")
    parser.add_argument("--records", type=Path, help="Write frame records as JSON Lines")
    parser.add_argument("--preview", action="store_true", help="Show a window (q or Esc to exit)")
    parser.add_argument("--web-port", type=int, help="Serve live preview on the local loopback interface")
    parser.add_argument("--max-frames", type=int, default=0, help="0 processes the entire input")
    parser.add_argument("--hsv-low", type=int, nargs=3, default=(24, 75, 65), metavar=("H", "S", "V"))
    parser.add_argument("--hsv-high", type=int, nargs=3, default=(85, 255, 255), metavar=("H", "S", "V"))
    parser.add_argument("--min-area", type=float, default=60, help="Minimum contour area in px²")
    parser.add_argument("--min-circularity", type=float, default=0.60)
    parser.add_argument("--track-buffer", type=int, default=15, help="Lost-track buffer in frames at 30 FPS")
    parser.add_argument("--match-thresh", type=float, default=0.8, help="ByteTrack first-pass match cost threshold")
    args = parser.parse_args()

    if any(not 0 <= lo <= hi <= limit for lo, hi, limit in zip(args.hsv_low, args.hsv_high, (179, 255, 255))):
        parser.error("HSV bounds must be ordered and within OpenCV ranges (179, 255, 255)")
    if not (math.isfinite(args.min_area) and args.min_area > 0 and 0 < args.min_circularity <= 1):
        parser.error("min-area must be positive and min-circularity must be in (0, 1]")
    if not (args.max_frames >= 0 and args.track_buffer >= 0 and 0 <= args.match_thresh <= 1):
        parser.error("frame counts must be nonnegative and match-thresh must be in [0, 1]")
    paths = [path.resolve() for path in (args.input, args.output, args.records) if path is not None]
    if len(set(paths)) != len(paths):
        parser.error("input, output and records paths must be distinct")
    if args.output is not None and args.output.suffix.lower() != ".mp4":
        parser.error("output video must have an .mp4 extension")

    try:
        if args.web_port is None:
            run(args)
        else:
            from .animal_dialogue import Preview

            web = Preview()
            web.set_state("正在打开视频源…")
            handler = web.handler("网球追踪调试", "橙色框表示候选球，绿色框和编号表示已确认的轨迹。")
            with ThreadingHTTPServer(("127.0.0.1", args.web_port), handler) as server:
                Thread(target=server.serve_forever, daemon=True).start()
                try:
                    run(args, web)
                finally:
                    server.shutdown()
    except (OSError, ImportError, ValueError, RuntimeError, cv2.error) as exc:
        parser.exit(1, f"Tennis tracking failed: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Stopped tennis tracking.\n")


if __name__ == "__main__":
    main()

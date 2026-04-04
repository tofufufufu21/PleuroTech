"""
camera_stream.py
================
Runs on the Raspberry Pi alongside app.py.
Captures frames from your webcam using OpenCV and
pushes them to Flask via a shared frame buffer.

Run this in a SEPARATE terminal from app.py:
    python3 camera_stream.py

The dashboard will automatically show the live feed.
"""

import cv2
import time
import threading
import numpy as np
 
# ── CONFIG ──────────────────────────────────────────────
CAMERA_INDEX  = 0        # 0 = first USB webcam
FRAME_WIDTH   = 640
FRAME_HEIGHT  = 480
FPS_LIMIT     = 15       # max frames per second to stream
JPEG_QUALITY  = 80       # 0-100, lower = faster but blurrier
# ────────────────────────────────────────────────────────

class CameraStream:
    """
    Reads frames from webcam in a background thread.
    Flask reads the latest frame whenever it needs one.
    """

    def __init__(self, index=0):
        self.cap = cv2.VideoCapture(index)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,  FRAME_WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
        self.cap.set(cv2.CAP_PROP_FPS, FPS_LIMIT)

        if not self.cap.isOpened():
            raise RuntimeError(
                f"Cannot open camera at index {index}.\n"
                f"Try: ls /dev/video* and change CAMERA_INDEX"
            )

        self.frame      = None
        self.lock       = threading.Lock()
        self.running    = True
        self.fps        = 0
        self._thread    = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()
        print(f"Camera started  {FRAME_WIDTH}x{FRAME_HEIGHT} @ {FPS_LIMIT}fps")

    def _capture_loop(self):
        prev_time = time.time()
        while self.running:
            ret, frame = self.cap.read()
            if not ret:
                print("Camera read failed — retrying...")
                time.sleep(0.5)
                continue

            # Encode to JPEG
            _, jpeg = cv2.imencode(
                '.jpg', frame,
                [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
            )

            with self.lock:
                self.frame = jpeg.tobytes()

            # FPS limiter
            elapsed = time.time() - prev_time
            sleep_t = max(0, (1.0 / FPS_LIMIT) - elapsed)
            time.sleep(sleep_t)
            self.fps   = 1.0 / max(time.time() - prev_time, 0.001)
            prev_time  = time.time()

    def get_frame(self):
        with self.lock:
            return self.frame

    def stop(self):
        self.running = False
        self.cap.release()


# ── Global stream instance (imported by app.py) ─────────
stream = None

def start_stream():
    global stream
    if stream is None:
        stream = CameraStream(CAMERA_INDEX)
    return stream

def get_latest_frame():
    global stream
    if stream is None:
        return None
    return stream.get_frame()


# ── Run standalone to test ───────────────────────────────
if __name__ == "__main__":
    print("Testing camera...")
    s = CameraStream(CAMERA_INDEX)
    time.sleep(2)

    for i in range(5):
        frame = s.get_frame()
        if frame:
            print(f"  Frame {i+1}: {len(frame)} bytes  OK")
        else:
            print(f"  Frame {i+1}: FAILED")
        time.sleep(0.5)

    # Save a test snapshot
    cap_test = cv2.VideoCapture(CAMERA_INDEX)
    ret, img  = cap_test.read()
    if ret:
        cv2.imwrite("test_snapshot.jpg", img)
        print("\nSaved test_snapshot.jpg — check it to verify camera angle!")
    cap_test.release()
    s.stop()
    print("Camera test done!")
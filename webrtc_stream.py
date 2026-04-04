"""
webrtc_stream.py
================
Runs on Raspberry Pi — serves live webcam via WebRTC.
Handles the signaling (offer/answer) so the browser
gets a true peer-to-peer video stream.

HOW TO RUN (on Raspberry Pi terminal):
    python3 webrtc_stream.py

This runs on port 8080.
Flask (app.py) still runs on port 5000.
Both must be running at the same time.
"""

import asyncio
import json
import logging
import cv2
import fractions
import time

from aiohttp import web
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
from aiortc.contrib.media import MediaPlayer
from av import VideoFrame
import numpy as np

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("webrtc")

# ── CONFIG ──────────────────────────────────────────────
CAMERA_INDEX = 0       # 0 = first USB webcam (your webcam)
FRAME_WIDTH  = 640
FRAME_HEIGHT = 480
FPS          = 15
WEBRTC_PORT  = 8080
# ────────────────────────────────────────────────────────

# Track all active peer connections so we can close them cleanly
pcs = set()


class WebcamTrack(VideoStreamTrack):
    """
    Reads frames from OpenCV webcam and
    sends them as a WebRTC video stream.
    """
    kind = "video"

    def __init__(self):
        super().__init__()
        self.cap = cv2.VideoCapture(CAMERA_INDEX)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,  FRAME_WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
        self.cap.set(cv2.CAP_PROP_FPS, FPS)
        self._timestamp = 0
        self._fps       = FPS

        if not self.cap.isOpened():
            raise RuntimeError(
                f"Cannot open camera at index {CAMERA_INDEX}.\n"
                f"Run: ls /dev/video*  and change CAMERA_INDEX"
            )
        logger.info(f"Camera opened: {FRAME_WIDTH}x{FRAME_HEIGHT} @ {FPS}fps")

    async def recv(self):
        """Called by aiortc each time a new frame is needed."""
        pts, time_base = await self.next_timestamp()

        ret, frame = self.cap.read()
        if not ret:
            # Return black frame if camera fails
            frame = np.zeros((FRAME_HEIGHT, FRAME_WIDTH, 3), dtype=np.uint8)
        else:
            # Convert BGR (OpenCV) → RGB (WebRTC)
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        video_frame        = VideoFrame.from_ndarray(frame, format="rgb24")
        video_frame.pts    = pts
        video_frame.time_base = time_base
        return video_frame

    def stop(self):
        super().stop()
        self.cap.release()


# ── SIGNALING ROUTES ─────────────────────────────────────

async def offer(request):
    """
    Browser sends SDP offer → Pi answers → WebRTC connection established.
    This is the signaling handshake.
    """
    params = await request.json()
    offer  = RTCSessionDescription(sdp=params["sdp"], type=params["type"])

    pc = RTCPeerConnection()
    pcs.add(pc)

    @pc.on("connectionstatechange")
    async def on_state():
        logger.info(f"Connection state: {pc.connectionState}")
        if pc.connectionState in ("failed", "closed"):
            await pc.close()
            pcs.discard(pc)

    # Add webcam video track to this peer connection
    track = WebcamTrack()
    pc.addTrack(track)

    # Process offer and create answer
    await pc.setRemoteDescription(offer)
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)

    return web.Response(
        content_type="application/json",
        text=json.dumps({
            "sdp":  pc.localDescription.sdp,
            "type": pc.localDescription.type
        })
    )


async def on_shutdown(app):
    """Close all peer connections when server shuts down."""
    coros = [pc.close() for pc in pcs]
    await asyncio.gather(*coros)
    pcs.clear()


# ── RUN SERVER ───────────────────────────────────────────

app_webrtc = web.Application()
app_webrtc.on_shutdown.append(on_shutdown)
app_webrtc.router.add_post("/offer", offer)


if __name__ == "__main__":
    logger.info(f"WebRTC signaling server starting on port {WEBRTC_PORT}")
    logger.info(f"Make sure app.py (Flask) is also running on port 5000")
    web.run_app(app_webrtc, port=WEBRTC_PORT)
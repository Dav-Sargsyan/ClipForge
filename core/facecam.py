"""Finding the streamer's webcam in the frame, to choose the layout of the vertical video.

YuNet (OpenCV's face detector) looks at frames from all clips. A small face that stays in one place →
a webcam overlay: its rectangle is found from the edges that stay put across frames (the overlay's border),
or estimated from the face size. A big face → the streamer fills the screen (IRL, just chatting): crop
around the face. No face → gameplay with a blurred background."""
import cv2
import numpy as np

from . import paths
from .log import log


def grab(video, times):
    cap = cv2.VideoCapture(str(video))
    frames = []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, img = cap.read()
        if ok and img is not None:
            frames.append(img)
    cap.release()
    return frames


def faces(img, det):
    h, w = img.shape[:2]
    scale = 960 / w
    small = cv2.resize(img, (960, int(h * scale)))
    det.setInputSize((small.shape[1], small.shape[0]))
    _, found = det.detect(small)
    out = []
    for f in (found if found is not None else []):
        x, y, fw, fh, score = f[0] / scale, f[1] / scale, f[2] / scale, f[3] / scale, f[14]
        if score > 0.75:
            out.append((x / w, y / h, fw / w, fh / h, float(score)))
    return out


def _cluster(all_faces, n_frames):
    """The face position seen most often (a webcam stays put), with how often it's seen."""
    best, best_n = None, 0
    for f in all_faces:
        cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
        near = [g for g in all_faces if abs(g[0] + g[2] / 2 - cx) < 0.06 and abs(g[1] + g[3] / 2 - cy) < 0.08]
        if len(near) > best_n:
            best, best_n = near, len(near)
    if not best:
        return None, 0.0
    med = np.median(np.array([g[:4] for g in best]), axis=0)
    return tuple(float(v) for v in med), best_n / max(1, n_frames)


def _persistent_edges(frames):
    """Edge strength that stays the same across frames (overlay borders), as (vertical, horizontal)."""
    vs, hs = [], []
    for img in frames[:16]:
        g = cv2.cvtColor(cv2.resize(img, (640, 360)), cv2.COLOR_BGR2GRAY).astype(np.float32)
        vs.append(np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)))
        hs.append(np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)))
    return np.min(vs, axis=0), np.min(hs, axis=0)   # min: only edges present in every frame


def _side(profile, lo, hi, fallback):
    """Strongest edge position in profile[lo:hi] (fractions), if it clearly stands out."""
    n = len(profile)
    a, b = max(0, int(lo * n)), min(n, int(hi * n))
    if b - a < 3:
        return fallback
    seg = profile[a:b]
    i = int(np.argmax(seg))
    if seg[i] > 3.0 * (np.median(profile) + 1e-3) and seg[i] > 8:
        return (a + i) / n
    return fallback


def cam_rect(face, frames):
    x, y, fw, fh = face
    cx, cy = x + fw / 2, y + fh / 2
    # estimate: a webcam shows head and shoulders, ~2.8 face heights tall, 16:9 like the frame
    # (in fractions of a 16:9 frame a 16:9 rectangle has w == h)
    h = min(1.0, fh * 2.8)
    w = h
    est = [cx - w / 2, cy - h * 0.45, cx + w / 2, cy + h * 0.55]
    if len(frames) >= 3:
        v, hz = _persistent_edges(frames)
        rows = slice(int(max(0, y) * 360), int(min(1, y + fh) * 360) + 1)
        cols = slice(int(max(0, x) * 640), int(min(1, x + fw) * 640) + 1)
        vprof = v[rows].mean(axis=0)     # over the face's rows: vertical borders left and right
        hprof = hz[:, cols].mean(axis=1)  # over the face's columns: borders above and below
        est[0] = _side(vprof, cx - fw * 3.5, x - fw * 0.4, est[0])
        est[2] = _side(vprof, x + fw * 1.4, cx + fw * 3.5, est[2])
        est[1] = _side(hprof, cy - fh * 4, y - fh * 0.3, est[1])
        est[3] = _side(hprof, y + fh * 1.3, cy + fh * 4.5, est[3])
    # close to a frame edge: snap to it (webcams sit in corners)
    est = [0.0 if est[0] < 0.035 else est[0], 0.0 if est[1] < 0.035 else est[1],
           1.0 if est[2] > 0.965 else est[2], 1.0 if est[3] > 0.965 else est[3]]
    est = [min(max(v, 0.0), 1.0) for v in est]
    return {"x": round(est[0], 4), "y": round(est[1], 4),
            "w": round(est[2] - est[0], 4), "h": round(est[3] - est[1], 4)}


def detect(videos_times):
    """videos_times: [(video_path, [seconds...])]. Returns {"layout", "facecam", "face_x"}."""
    det = cv2.FaceDetectorYN.create(str(paths.YUNET), "", (320, 320), 0.7, 0.3, 50)
    frames, found = [], []
    for video, times in videos_times:
        for img in grab(video, times):
            frames.append(img)
            found += faces(img, det)
    if not frames:
        return {"layout": "blur", "facecam": None, "face_x": 0.5}
    face, share = _cluster(found, len(frames))
    log(f"facecam: {len(frames)} frames, {len(found)} faces, main face {face} in {share:.0%} of frames")
    if face is None or share < 0.35:
        return {"layout": "blur", "facecam": None, "face_x": 0.5}
    x, y, fw, fh = face
    if fw > 0.13:   # a big face: the camera is the picture
        return {"layout": "crop", "facecam": None, "face_x": round(x + fw / 2, 4)}
    return {"layout": "facecam", "facecam": cam_rect(face, frames), "face_x": round(x + fw / 2, 4)}

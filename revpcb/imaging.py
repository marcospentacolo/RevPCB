"""Procesamiento de imágenes: perspectiva, recorte, rotación y filtros (OpenCV)."""
import json
import math

import cv2
import numpy as np
from PySide6.QtGui import QImage, QPixmap

WORK_MAX = 2600   # lado máximo de la imagen de trabajo (px)


def decode(data):
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError("Formato de imagen no reconocido")
    if img.dtype != np.uint8:
        img = cv2.convertScaleAbs(img, alpha=255.0 / max(1, int(img.max())))
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
        a = img[:, :, 3:4].astype(np.float32) / 255.0
        img = (img[:, :, :3].astype(np.float32) * a + 255 * (1 - a)).astype(np.uint8)
    return np.ascontiguousarray(img)


def to_qimage(img):
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()


def to_pixmap(img):
    return QPixmap.fromImage(to_qimage(img))


def encode_png(img):
    ok, buf = cv2.imencode(".png", img)
    return buf.tobytes() if ok else b""


# ------------------------------------------------------------------ geometría

def quad_size(quad, aspect=None):
    q = np.array(quad, np.float32)
    w = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
    h = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
    if aspect:
        h = w * aspect
    s = min(1.0, WORK_MAX / max(w, h, 1))
    return max(8, int(round(w * s))), max(8, int(round(h * s)))


def geometry_key(info, aspect):
    return json.dumps([info.get("quad"), info.get("rotate"), info.get("flip_h"), info.get("flip_v"), aspect])


def geometry(img, info, aspect=None):
    """Original → (perspectiva/recorte) → rotación → espejado, a resolución de trabajo."""
    quad = info.get("quad")
    if quad:
        w, h = quad_size(quad, aspect)
        src = np.array(quad, np.float32)
        dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32)
        m = cv2.getPerspectiveTransform(src, dst)
        out = cv2.warpPerspective(img, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    else:
        h, w = img.shape[:2]
        s = WORK_MAX / max(w, h)
        out = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else img.copy()
    rot = (info.get("rotate", 0) // 90) % 4
    if rot == 1:
        out = cv2.rotate(out, cv2.ROTATE_90_CLOCKWISE)
    elif rot == 2:
        out = cv2.rotate(out, cv2.ROTATE_180)
    elif rot == 3:
        out = cv2.rotate(out, cv2.ROTATE_90_COUNTERCLOCKWISE)
    if info.get("flip_h"):
        out = cv2.flip(out, 1)
    if info.get("flip_v"):
        out = cv2.flip(out, 0)
    return np.ascontiguousarray(out)


def order_corners(pts):
    """Ordena 4 puntos: arriba-izq, arriba-der, abajo-der, abajo-izq."""
    pts = np.array(pts, np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return [pts[np.argmin(s)].tolist(), pts[np.argmin(d)].tolist(),
            pts[np.argmax(s)].tolist(), pts[np.argmax(d)].tolist()]


def detect_board(img):
    """Intenta encontrar el contorno de la placa. Devuelve 4 esquinas o None."""
    h, w = img.shape[:2]
    s = 1000 / max(h, w)
    small = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    best = None
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    candidates = []
    edges = cv2.Canny(gray, 30, 100)
    candidates.append(cv2.dilate(edges, np.ones((5, 5), np.uint8), iterations=2))
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    candidates += [th, 255 - th]
    area_img = small.shape[0] * small.shape[1]
    for mask in candidates:
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            a = cv2.contourArea(c)
            if a < 0.08 * area_img or a > 0.985 * area_img:
                continue
            hull = cv2.convexHull(c)
            peri = cv2.arcLength(hull, True)
            quad = None
            for eps in (0.01, 0.02, 0.03, 0.05, 0.08):
                ap = cv2.approxPolyDP(hull, eps * peri, True)
                if len(ap) == 4:
                    quad = ap.reshape(4, 2)
                    break
            if quad is None:
                quad = cv2.boxPoints(cv2.minAreaRect(hull))
            if best is None or a > best[0]:
                best = (a, quad)
    if best is None:
        return None
    return order_corners(np.array(best[1], np.float32) / s)


# ------------------------------------------------------------------ filtros

def params_key(params):
    return json.dumps(params, sort_keys=True)


def _lut(brightness, contrast, gamma):
    x = np.arange(256, dtype=np.float32) / 255.0
    factor = ((contrast + 100) / 100.0) ** 2
    x = (x - 0.5) * factor + 0.5 + brightness / 200.0
    x = np.clip(x, 0, 1)
    g = max(0.05, gamma / 100.0)
    x = np.power(x, 1.0 / g)
    return np.clip(x * 255 + 0.5, 0, 255).astype(np.uint8)


def apply_filters(img, p):
    out = img
    # ruido
    m, s = p.get("denoise", "none"), max(1, int(p.get("denoise_strength", 5)))
    if m == "median":
        out = cv2.medianBlur(out, 2 * max(1, s // 3) + 1)
    elif m == "gaussian":
        k = 2 * max(1, s // 3) + 1
        out = cv2.GaussianBlur(out, (k, k), 0)
    elif m == "bilateral":
        out = cv2.bilateralFilter(out, 9, s * 8, 5 + s)
    elif m == "nlmeans":
        out = cv2.fastNlMeansDenoisingColored(out, None, s, s, 7, 21)
    # color
    if p.get("auto_wb"):
        f = out.astype(np.float32)
        means = f.reshape(-1, 3).mean(axis=0)
        f *= means.mean() / np.maximum(means, 1)
        out = np.clip(f, 0, 255).astype(np.uint8)
    t = p.get("temperature", 0)
    if t:
        f = out.astype(np.float32)
        f[:, :, 2] *= 1 + t / 250.0
        f[:, :, 0] *= 1 - t / 250.0
        out = np.clip(f, 0, 255).astype(np.uint8)
    if p.get("brightness", 0) or p.get("contrast", 0) or p.get("gamma", 100) != 100:
        out = cv2.LUT(out, _lut(p.get("brightness", 0), p.get("contrast", 0), p.get("gamma", 100)))
    sat, hue = p.get("saturation", 0), p.get("hue", 0)
    if sat or hue:
        hsv = cv2.cvtColor(out, cv2.COLOR_BGR2HSV)
        if hue:
            hsv[:, :, 0] = ((hsv[:, :, 0].astype(np.int16) + int(round(hue / 2))) % 180).astype(np.uint8)
        if sat:
            ch = hsv[:, :, 1].astype(np.float32) * (1 + sat / 100.0)
            hsv[:, :, 1] = np.clip(ch, 0, 255).astype(np.uint8)
        out = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    # detalle
    c = p.get("clahe", 0)
    if c:
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        cl = cv2.createCLAHE(clipLimit=c / 10.0 * 4 + 0.5, tileGridSize=(8, 8))
        lab[:, :, 0] = cl.apply(lab[:, :, 0])
        out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    a = p.get("sharpness", 0)
    if a:
        r = max(0.3, p.get("sharp_radius", 15) / 10.0)
        blur = cv2.GaussianBlur(out, (0, 0), r)
        out = cv2.addWeighted(out, 1 + a / 100.0, blur, -a / 100.0, 0)
    # modo
    ch = p.get("channel", "all")
    if ch != "all":
        idx = {"b": 0, "g": 1, "r": 2}[ch]
        out = cv2.cvtColor(np.ascontiguousarray(out[:, :, idx]), cv2.COLOR_GRAY2BGR)
    elif p.get("grayscale"):
        out = cv2.cvtColor(cv2.cvtColor(out, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    if p.get("threshold"):
        g = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
        b = int(p.get("threshold_block", 31)) | 1
        g = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, max(3, b), 4)
        out = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
    if p.get("invert"):
        out = 255 - out
    return np.ascontiguousarray(out)


PRESETS = {
    "Sin ajustes": {},
    "Pistas (contraste alto)": {"contrast": 35, "clahe": 5, "sharpness": 80, "saturation": 30,
                                "denoise": "bilateral", "denoise_strength": 6},
    "Serigrafía y textos": {"contrast": 20, "clahe": 6, "sharpness": 120, "sharp_radius": 10,
                            "grayscale": True, "denoise": "median", "denoise_strength": 3},
    "Pistas a contraluz": {"contrast": 45, "gamma": 80, "saturation": -100, "clahe": 4, "invert": False},
    "Blanco y negro (umbral)": {"denoise": "bilateral", "denoise_strength": 8, "threshold": True,
                                "threshold_block": 41},
    "Foto oscura": {"brightness": 25, "gamma": 150, "clahe": 4, "denoise": "nlmeans", "denoise_strength": 6},
}


def board_image(processed, board_w, board_h, flip=None, matrix=None):
    """Lleva una cara procesada al plano común de la placa (mismo tamaño, cara inferior espejada) y, si hay
    alineación por puntos, la corrige para que coincida con la cara superior."""
    out = processed
    if out.shape[1] != board_w or out.shape[0] != board_h:
        out = cv2.resize(out, (board_w, board_h), interpolation=cv2.INTER_AREA)
    if flip == "h":
        out = cv2.flip(out, 1)
    elif flip == "v":
        out = cv2.flip(out, 0)
    if matrix is not None:
        if np.allclose(matrix[2], [0, 0, 1]):
            out = cv2.warpAffine(out, matrix[:2], (board_w, board_h), flags=cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
        else:
            out = cv2.warpPerspective(out, matrix, (board_w, board_h), flags=cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    return np.ascontiguousarray(out)


def align_pairs(align, w, h):
    """Pares de puntos (inferior → superior) en píxeles del plano de la placa."""
    if not align:
        return np.zeros((0, 2), np.float32), np.zeros((0, 2), np.float32)
    n = min(len(align.get("top", [])), len(align.get("bottom", [])))
    t = np.float32([[u * w, v * h] for u, v in align["top"][:n]]).reshape(-1, 2)
    b = np.float32([[u * w, v * h] for u, v in align["bottom"][:n]]).reshape(-1, 2)
    return b, t


def align_matrix(align, w, h):
    """Transformación 3×3 que lleva la cara inferior sobre la superior a partir de los pares de puntos.
    3 pares: afín exacta (posición, tamaño, giro, inclinación y espejado). 4 pares: perspectiva exacta.
    Más pares: perspectiva por mínimos cuadrados (promedia los errores de marcado).
    Devuelve (matriz, tipo, error_rms_px) o (None, motivo, None)."""
    b, t = align_pairs(align, w, h)
    n = len(b)
    if n < 3:
        return None, f"faltan pares de puntos ({n} de 3)", None
    if n == 3:
        def area2(p):      # doble del área del triángulo
            return abs(float((p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0])))

        if min(area2(b), area2(t)) < 2e-3 * w * h:
            return None, "los 3 puntos están casi en línea: elegí puntos bien separados (como un triángulo)", None
        m = np.vstack([cv2.getAffineTransform(b, t), [0, 0, 1]]).astype(np.float64)
        kind = "afín (posición, tamaño y giro)"
    else:
        m, _ = cv2.findHomography(b, t, 0)
        kind = "perspectiva" + (" exacta" if n == 4 else f" promediando {n} pares")
        if m is None:
            return None, "no se pudo calcular: revisá que los puntos no estén todos en línea", None
    if not np.all(np.isfinite(m)) or abs(np.linalg.det(m[:2, :2])) < 1e-6:
        return None, "los puntos no sirven para alinear (revisá el orden de los pares)", None
    proj = cv2.perspectiveTransform(b.reshape(-1, 1, 2), m).reshape(-1, 2)
    rms = float(np.sqrt(np.mean(np.sum((proj - t) ** 2, axis=1))))
    return m, kind, rms


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])

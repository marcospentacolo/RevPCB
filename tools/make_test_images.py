"""Fotos sintéticas de una placa doble faz para probar el programa."""
import os
import sys

import cv2
import numpy as np

OUT = sys.argv[1]
W, H = 1500, 1000
rng = np.random.default_rng(3)

# pads pasantes en coordenadas de la cara superior
dip = [(600 + (0 if i < 4 else 300), 350 + (i if i < 4 else 7 - i) * 100) for i in range(8)]
r1 = [(250, 300), (250, 700)]
r2 = [(1150, 400), (1350, 400)]
j1 = [(1250, 700 + 0), (1300, 700), (1350, 700)]
pads = dip + r1 + r2 + j1


def board(top):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (40, 110, 30) if top else (35, 95, 28)
    cu = (70, 170, 200)
    tr = [((250, 300), (600, 350)), ((600, 450), (450, 450)), ((450, 450), (250, 700)),
          ((900, 350), (1150, 400)), ((900, 650), (1250, 700))] if top else \
         [((600, 650), (600, 850)), ((600, 850), (1300, 850)), ((1300, 850), (1300, 700)),
          ((1350, 400), (1350, 700)), ((900, 450), (1000, 450)), ((1000, 450), (1000, 250)),
          ((1000, 250), (250, 250)), ((250, 250), (250, 300))]
    for a, b in tr:
        if not top:
            a, b = (W - a[0], a[1]), (W - b[0], b[1])
        cv2.line(img, a, b, cu, 14, cv2.LINE_AA)
    for x, y in pads:
        if not top:
            x = W - x
        cv2.circle(img, (x, y), 22, cu, -1, cv2.LINE_AA)
        cv2.circle(img, (x, y), 7, (20, 20, 20), -1, cv2.LINE_AA)
    if top:
        cv2.rectangle(img, (630, 320), (870, 780), (230, 230, 230), 2)
        cv2.putText(img, "U1", (700, 300), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (240, 240, 240), 2)
        cv2.putText(img, "R1", (180, 510), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (240, 240, 240), 2)
        cv2.putText(img, "R2", (1220, 360), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (240, 240, 240), 2)
        cv2.putText(img, "J1", (1280, 650), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (240, 240, 240), 2)
        cv2.rectangle(img, (220, 330), (280, 670), (30, 60, 140), -1)
    return img


def photo(img, corners, size=(2400, 1800)):
    bg = np.full((size[1], size[0], 3), (170, 165, 160), np.uint8)
    bg = cv2.GaussianBlur((bg + rng.normal(0, 18, bg.shape)).clip(0, 255).astype(np.uint8), (0, 0), 6)
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    m = cv2.getPerspectiveTransform(src, np.float32(corners))
    warped = cv2.warpPerspective(img, m, size)
    mask = cv2.warpPerspective(np.full((H, W), 255, np.uint8), m, size)
    out = np.where(mask[:, :, None] > 0, warped, bg)
    out = cv2.GaussianBlur(out, (0, 0), 1.4)
    out = (out.astype(np.float32) * 0.8 + rng.normal(0, 9, out.shape)).clip(0, 255).astype(np.uint8)
    return out


os.makedirs(OUT, exist_ok=True)
cv2.imwrite(os.path.join(OUT, "placa_superior.jpg"), photo(board(True), [[330, 260], [2080, 340], [2010, 1560], [280, 1480]]))
cv2.imwrite(os.path.join(OUT, "placa_inferior.jpg"), photo(board(False), [[400, 300], [2120, 250], [2150, 1500], [350, 1530]]))
print("ok")

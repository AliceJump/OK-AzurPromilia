"""小玉随角色移动的折扇。蓄能时扇骨完全展开，结缘后粉色扇面逐渐合拢。"""

from dataclasses import dataclass

import cv2
import numpy as np

from src.image.combat_hud import hud_crop
from src.image.team_portraits import valid_frame


@dataclass(frozen=True)
class FanReading:
    angle: float  # 单侧扇骨与竖直方向的夹角，完全打开时约 60 度。
    lit: bool

    @property
    def bonded(self):
        return self.lit and self.angle <= 56


_ANGLES = np.arange(4, 65, 2)
_RADIANS = np.deg2rad(_ANGLES)[:, None]
_RADII = np.array([25, 30, 36, 42, 48, 52])


def _ray_offsets(normal_offset):
    # 沿左右扇骨各取六点，也取白边外侧的底色，用于排除明亮的场景物体。
    dx = np.sin(_RADIANS) * _RADII + np.cos(_RADIANS) * normal_offset
    dy = np.cos(_RADIANS) * _RADII - np.sin(_RADIANS) * normal_offset
    return np.rint(dx).astype(int), np.rint(dy).astype(int)


_SPOKES = tuple(_ray_offsets(offset) for offset in (-1, 0, 1, 4, 6))


def read_xiaoyu_fan(frame) -> FanReading | None:
    if not valid_frame(frame):
        return None
    region = hud_crop(frame, 925, 420, 1535, 940)
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    white = cv2.inRange(hsv, (0, 0, 195), (180, 45, 255))
    _, _, stats, centers = cv2.connectedComponentsWithStats(white)
    x, y, w, h, area = stats[1:].T
    candidates = ((w >= 3) & (w <= 15) & (h >= 8) & (h <= 16)
                  & (area >= .48 * w * h) & (area < .87 * w * h)
                  & (x > 58) & (x + w < region.shape[1] - 58)
                  & (y > 58) & (y + h + 2 < region.shape[0]))
    y, w, h = y[candidates], w[candidates], h[candidates]
    cx = np.rint(centers[1:, 0][candidates]).astype(int)
    cy = y + h + 1
    # 扇轴上的白色花瓣末端有分叉。即使扇面被技能染白也能找到扇轴。
    tip = y + h - 2
    leg = np.maximum(1, w // 4)
    shape = ((white[y + h // 2, cx] > 0) & (white[y - 1, cx] == 0)
             & (white[tip, cx] == 0) & (white[cy, cx] == 0)
             & ((white[tip, cx - leg] | white[tip, cx + leg]) > 0))
    cx, cy = cx[shape], cy[shape]
    if not len(cx):
        return None

    brightness = region.min(axis=2).astype(np.float32)
    samples = [np.minimum(brightness[cy[:, None, None] - dy, cx[:, None, None] - dx],
                          brightness[cy[:, None, None] - dy, cx[:, None, None] + dx])
               for dx, dy in _SPOKES]
    edge = np.maximum.reduce(samples[:3])
    outside = (samples[3] + samples[4]) / 2
    score = np.minimum(edge.mean(axis=2) - 184, (edge - outside).mean(axis=2))
    pivot, opening = np.unravel_index(score.argmax(), score.shape)
    if score[pivot, opening] < 32:
        return None

    angle = _ANGLES[opening]
    rays = np.deg2rad(angle * np.array([-.45, 0, .45]))[:, None]
    radii = np.array([39, 45, 50, 53])
    px = cx[pivot] + np.rint(np.sin(rays) * radii).astype(int)
    py = cy[pivot] - np.rint(np.cos(rays) * radii).astype(int)
    b, g, r = region[py, px].astype(int).transpose(2, 0, 1)
    pink = (b > 162) & (r > 155) & (np.minimum(b, r) > g + 8)
    return FanReading(float(angle), np.count_nonzero(pink) >= 7)

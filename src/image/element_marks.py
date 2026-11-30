"""读取角色血条上方居中排列的元素印记，坐标基于 1920×1080。"""

import cv2
import numpy as np

from src.image.combat_hud import hud_crop
from src.image.team_portraits import valid_frame

ELEMENTS = ("fire", "water", "ice", "wind", "wood", "earth", "lightning", "light", "dark")

# 一颗小球占一个 27px 槽，大球和右下角的 V 共占两个槽。因此奇偶两种排列相差半格。
_LEFT, _TOP = 470, 943
_CENTERS = np.rint(988 - _LEFT + np.arange(-36, 37) * 13.5).astype(int)
_HUE_LIMITS = (7, 12, 19, 36, 73, 90, 108, 124)
_BY_HUE = ("fire", "earth", "wind", "light", "wood", "ice", "water", "lightning", "dark")
_ANGLES = np.arange(16) * np.pi / 8


def _orb_color(hsv, x, y, radius):
    # 中心饱和度较高的像素保留底色，避开两侧偏白的高光和 V 的描边。
    patch = hsv[y-radius:y+radius+1, x-radius:x+radius+1]
    yy, xx = np.ogrid[-radius:radius+1, -radius:radius+1]
    pixels = patch[(xx * xx + yy * yy <= radius * radius) & (patch[:, :, 2] >= 125)]
    if len(pixels) < radius * radius:
        return None
    pigment = pixels[pixels[:, 1] >= max(53, np.median(pixels[:, 1]))]
    if len(pigment) < radius * radius // 2:
        return None
    hues = (pigment[:, 0].astype(int) + 20) % 180 - 20
    hue = np.median(hues)
    if np.median(abs(hues - hue)) > 5 or not -10 <= hue <= 150:
        return None
    return _BY_HUE[np.searchsorted(_HUE_LIMITS, hue, side="right")]


def _bright_discs(bgr, y, radius, angles):
    def ring(r):
        dx = np.rint(r * np.cos(angles)).astype(int)
        dy = np.rint(r * np.sin(angles)).astype(int)
        return bgr[y + dy, _CENTERS[:, None] + dx]

    rim = ring(radius)
    edge = np.abs(rim - ring(radius + 5)).max(axis=2)
    return (rim.max(axis=2).mean(axis=1) > 178) & ((edge > 22).mean(axis=1) > .50)


def _small_orbs(bgr, hsv):
    # 小球亮边呈圆形，左上和右下各有一处接近白色的高光。
    y = 970 - _TOP
    sat = hsv[:, :, 1].astype(np.int16)
    core = sat[y-2:y+3, _CENTERS].mean(axis=0)
    glints = np.minimum(sat[y-6:y-2, _CENTERS-5].min(axis=0),
                        sat[y+2:y+7, _CENTERS+5].min(axis=0))
    # 相邻球的高光也会落在两球中间的候选圆上，但中间空隙的底色比两侧球心都淡。
    centers = bgr[y-2:y+3, _CENTERS[:, None] + np.arange(-2, 3)]
    chroma = (centers.max(axis=3) - centers.min(axis=3)).mean(axis=(0, 2))
    padded = np.pad(chroma, 1)
    between_orbs = chroma + 18 < np.minimum(padded[:-2], padded[2:])
    return _bright_discs(bgr, y, 8, _ANGLES) & (core - glints > 24) & ~between_orbs


def _five_stacks(region):
    # V 的粗左笔与细右笔相向收拢。仅有一条亮弧时可能是新印记生成的光圈。
    gray = region.min(axis=2).astype(np.int16)
    ys = np.arange(970, 985) - _TOP
    dx = np.rint(np.linspace(10, 15, len(ys))).astype(int)
    x = _CENTERS[:, None] + dx
    stroke = np.maximum(gray[ys, x], gray[ys, x + 1])
    border = np.minimum(gray[ys, x - 3], gray[ys, x + 4])
    left_leg = ((stroke > 169) & (stroke - border > 52)).sum(axis=1) >= 12
    if not left_leg.any():
        return left_leg
    ys = np.arange(969, 979) - _TOP
    x = _CENTERS[:, None] + np.rint(np.linspace(22, 19, len(ys))).astype(int)
    stroke = np.maximum.reduce([gray[ys, x - 1], gray[ys, x], gray[ys, x + 1]])
    inside = np.minimum(gray[ys, x - 2], gray[ys, x - 3])
    outside = np.minimum(gray[ys, x + 2], gray[ys, x + 3])
    right_leg = (stroke - np.maximum(inside, outside) > 38).sum(axis=1) >= 6
    return left_leg & right_leg


def read_element_marks(frame) -> dict[str, int]:
    counts = dict.fromkeys(ELEMENTS, 0)
    if not valid_frame(frame):
        return counts
    region = hud_crop(frame, _LEFT, _TOP, 1506, 991)
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    bgr = region.astype(np.int16)
    small = _small_orbs(bgr, hsv)
    large = _five_stacks(region)
    if large.any():
        # V 覆盖球的右下角，只检查其余圆弧。
        large &= _bright_discs(bgr, 966 - _TOP, 13, _ANGLES[4:])
    # 从两种居中排列中选出连续的 HUD 槽，排除背景中恰好明亮的花草、粒子。
    orbs = {}
    for i in np.flatnonzero(small | large):
        big = bool(large[i])
        color = _orb_color(hsv, _CENTERS[i], (966 if big else 970) - _TOP, 8 if big else 6)
        if color is not None:
            orbs[i - len(_CENTERS) // 2] = (color, 5 if big else 1)
    best, best_score = [], (0, 0)
    starts = {left for i in orbs for left in (i, i - 2) if left <= 0}
    for left in sorted(starts):
        # 获取或消耗印记时会短暂闪白，容许一格不可读，只计入实际读到的球。
        i, gaps, marks = left, 0, []
        while i <= -left and gaps <= 1:
            if i in orbs:
                color, count = orbs[i]
                marks.append((color, count))
                i += 4 if count == 5 else 2
            else:
                gaps += 1
                i += 2
        # 证据相同时，完整的居中排列比依赖空位和背景亮斑的长排列可靠。
        score = (len(marks) - gaps, -gaps)
        if i == 2 - left and gaps <= 1 and score > best_score:
            best, best_score = marks, score
    for color, count in best:
        counts[color] += count
    return counts

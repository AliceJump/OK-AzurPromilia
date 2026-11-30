"""战斗 HUD。所有坐标均为 1920×1080 游戏客户区的逻辑坐标。"""

from dataclasses import dataclass

import cv2
import numpy as np

from src.image.team_portraits import valid_frame


def hud_crop(frame, left, top, right, bottom):
    height, width = frame.shape[:2]
    region = frame[round(top * height / 1080):round(bottom * height / 1080),
                   round(left * width / 1920):round(right * width / 1920), :3]
    size = (right - left, bottom - top)
    if region.shape[:2] == size[::-1]:
        return region
    return cv2.resize(region, size, interpolation=cv2.INTER_LINEAR)


def _has_challenge_timer(frame):
    # MM:SS 的四个白色数字，同一基线，中央留出冒号。左侧文字随游戏语言变化。
    timer = hud_crop(frame, 835, 146, 1085, 197)
    white = cv2.inRange(cv2.cvtColor(timer, cv2.COLOR_BGR2HSV), (0, 0, 177), (180, 62, 255))
    stats = cv2.connectedComponentsWithStats(white)[2][1:]
    digits = sorted((x, x + w) for x, y, w, h, area in stats
                    if 14 <= y <= 21 and 3 <= w <= 14 and 13 <= h <= 20 and area >= 16)
    for a, b, c, d in zip(digits, digits[1:], digits[2:], digits[3:]):
        if 1 <= b[0] - a[1] <= 8 and 7 <= c[0] - b[1] <= 17 and 1 <= d[0] - c[1] <= 8:
            return True
    return False


def _has_enemy_bar(frame):
    # 小怪头顶、首领画面上方的红色血条。横向开运算去掉角色、伤害数字和粒子。
    region = hud_crop(frame, 120, 50, 1800, 900)
    small = cv2.resize(region, (840, 425), interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(small.astype(np.int16))
    red = ((r > 177) & (r - g > 98) & (r - b > 95) & (abs(g - b) < 34)).astype(np.uint8)
    bars = cv2.morphologyEx(red, cv2.MORPH_OPEN, np.ones((1, 22), np.uint8))
    for x, y, w, h, area in cv2.connectedComponentsWithStats(bars)[2][1:]:
        if 1 <= h <= 8 and w >= max(24, 10 * h) and area >= 0.68 * w * h:
            return True
    return False


def battle_visible(frame):
    return valid_frame(frame) and (_has_challenge_timer(frame) or _has_enemy_bar(frame))


@dataclass(frozen=True)
class BossState:
    fury: bool = False
    can_break_shield: bool = False
    broken: bool = False


def _shield_prompt(frame):
    # 金色盾徽下有一个圆形键帽。F 的两条横笔和竖笔须同时比键帽底色亮。
    icon = hud_crop(frame, 1033, 420, 1093, 480)
    gold = cv2.inRange(cv2.cvtColor(icon, cv2.COLOR_BGR2HSV), (2, 65, 83), (34, 255, 255))
    if np.mean(icon.min(axis=2) > 194) < .20 or np.count_nonzero(gold) < .23 * gold.size:
        return False
    key = hud_crop(frame, 1052, 500, 1076, 519).min(axis=2)
    strokes = min(key[3:7, 10:15].mean(axis=1).max(), key[8:12, 10:14].mean(axis=1).max(),
                  key[6:16, 8:10].mean())
    backdrop = (key[7:9, 11:15].mean() + key[12:16, 11:15].mean()) / 2
    return bool(strokes > 177 and strokes - backdrop > 14)


def read_boss_state(frame) -> BossState:
    if not valid_frame(frame):
        return BossState()
    bar = hud_crop(frame, 655, 75, 1265, 150)
    # 血条外框的上下亮线横贯画面，残血、扣血白条和背后的火焰都不改变它们的位置。
    gray = cv2.cvtColor(bar, cv2.COLOR_BGR2GRAY).astype(np.int16)
    top = gray[13:16].max(axis=0) - gray[16:18].min(axis=0)
    bottom = gray[31:34].max(axis=0) - gray[28:31].min(axis=0)
    b, g, r = bar[22, :60].astype(np.int16).T
    red_fill = np.mean((r > 180) & (r - g > 80) & (r - b > 90)) > .70
    if np.mean(top > 10) < .42 or (np.mean(bottom > 12) < .64 and not red_fill):
        return BossState()

    hue = cv2.cvtColor(bar, cv2.COLOR_BGR2HSV)
    orange = cv2.inRange(hue, (0, 94, 151), (32, 255, 255))
    # FURY 是架势条下的斜体橙字，血条两端上方同时燃起火焰。
    word = orange[55:72, 280:337]
    fury = (all(np.count_nonzero(section) > .18 * section.size for section in np.array_split(word, 4, axis=1))
            and all(np.mean(end > 0) > .13 for end in (orange[:15, :155], orange[:15, -155:])))

    # BREAK 的五个金色大写字母位于架势条正中。入场缩放和扫光可使个别笔画相连。
    badge = cv2.inRange(hue[38:49, 270:341], (2, 95, 162), (32, 255, 255))
    glyphs = cv2.connectedComponentsWithStats(badge)[2][1:]
    letters = [(x, x + w) for x, y, w, h, area in glyphs
               if y <= 2 and 4 <= w <= 20 and h >= 7 and 16 <= area <= 145]
    broken = len(letters) >= 3 and max(right for _, right in letters) - min(left for left, _ in letters) >= 34
    return BossState(fury=fury, can_break_shield=not broken and _shield_prompt(frame), broken=bool(broken))


_RING_ANGLES = np.linspace(0, 2 * np.pi, 32, endpoint=False)
_RING_X = np.rint(40 + 36.5 * np.cos(_RING_ANGLES)).astype(int)
_RING_Y = np.rint(40 + 36.5 * np.sin(_RING_ANGLES)).astype(int)
_DIGIT_KERNEL = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))


def skill_ready(frame, key):
    if not valid_frame(frame):
        return False
    if key in ("r", "q"):
        # 能量满时整圈发白光；积蓄中的蓝色弧线和冷却数字都不会点亮整圈。
        x = 1840 if key == "r" else 1644
        ring = hud_crop(frame, x - 40, 946, x + 41, 1027)
        return np.count_nonzero(ring[_RING_Y, _RING_X].min(axis=1) > 166) >= 23

    # E 没有充能环。白顶帽提取深色描边内的细笔画，读到个位数时也能与明亮的技能图案分开。
    brightness = hud_crop(frame, 1719, 968, 1766, 1005).min(axis=2)
    strokes = cv2.morphologyEx(brightness, cv2.MORPH_TOPHAT, _DIGIT_KERNEL)
    # 小尺寸客户区重新采样后细笔画对比度下降，保留更亮的笔画中心。
    contrast, white = (40, 175) if frame.shape[0] < 1080 else (60, 155)
    digits = ((strokes > contrast) & (brightness > white)).astype(np.uint8)
    return not any(9 <= x <= 25 and 9 <= y <= 14 and 3 <= w <= 14 and 13 <= h <= 19
                   for x, y, w, h, _ in cv2.connectedComponentsWithStats(digits)[2][1:])

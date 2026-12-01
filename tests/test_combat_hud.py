import unittest
from pathlib import Path

import cv2
import numpy as np

from src.image.combat_hud import BossState, battle_visible, read_boss_state, skill_ready
from src.image.element_marks import ELEMENTS, _orb_color, read_element_marks
from src.image.xiaoyu_fan import read_xiaoyu_fan

FIXTURES = Path(__file__).parent / "fixtures" / "combat"


def hud_frames(name, count, x, y):
    # 实机裁图按时间顺序纵向排列，保留测试所需的 HUD，不包含玩家信息。
    samples = np.vsplit(cv2.imread(str(FIXTURES / name)), count)
    for sample in samples:
        frame = np.zeros((1080, 1920, 3), np.uint8)
        h, w = sample.shape[:2]
        frame[y:y + h, x:x + w] = sample
        yield frame


class TestCombatHud(unittest.TestCase):
    def test_mark_counts_from_battle_frames(self):
        expected = [
            {}, {"water": 1}, {"water": 2}, {"water": 3},
            {"water": 4, "wind": 2, "wood": 1, "light": 1},
            {"water": 5, "wood": 2, "fire": 1, "light": 1},
            {"water": 5, "wood": 3, "wind": 3, "light": 2},
            {"light": 5, "water": 4, "wood": 2, "lightning": 1},
            # 新印记生成时只有光圈，旁边的普通风球不能因此读成五层。
            {"wood": 3, "wind": 2, "water": 1, "light": 1},
            {"light": 5, "water": 4, "wood": 2, "dark": 1},
        ]
        for frame, marks in zip(hud_frames("element_marks.png", len(expected), 750, 943), expected, strict=True):
            for size in [(1280, 720), (1920, 1080), (2560, 1440)]:
                with self.subTest(marks=marks, size=size):
                    bgra = cv2.cvtColor(cv2.resize(frame, size), cv2.COLOR_BGR2BGRA)
                    self.assertEqual(read_element_marks(bgra), dict.fromkeys(ELEMENTS, 0) | marks)

    def test_marks_from_all_nine_game_help_pages(self):
        # 帮助插画按实机 V 的位置和比例对齐。暗印记页只有缩略图，可以核对球心颜色。
        colors = cv2.imread(str(FIXTURES / "mark_colors.png"))
        for element, patch in zip(ELEMENTS, np.vsplit(colors, 9), strict=True):
            with self.subTest(element=element):
                hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
                self.assertEqual(_orb_color(hsv, 55, 23, 8), element)
                if element != "dark":
                    frame = np.zeros((1080, 1920, 3), np.uint8)
                    frame[943:991, 919:1047] = patch
                    self.assertEqual(read_element_marks(frame), dict.fromkeys(ELEMENTS, 0) | {element: 5})

    def test_two_five_stacks_after_a_small_orb(self):
        sheet = cv2.imread(str(FIXTURES / "element_marks.png"))
        rows = np.vsplit(sheet, sheet.shape[0] // 48)
        frame = np.zeros((1080, 1920, 3), np.uint8)
        # 用实机裁图拼出火小球、水 V、光 V；两个 V 的字形分别属于左侧的大球。
        frame[943:991, 921:948] = rows[5][:, 265:292]
        frame[943:991, 945:998] = rows[5][:, 154:207]
        frame[943:991, 999:1052] = rows[7][:, 114:167]
        expected = dict.fromkeys(ELEMENTS, 0) | {"fire": 1, "water": 5, "light": 5}
        for size in [(1280, 720), (1920, 1080), (2560, 1440)]:
            with self.subTest(size=size):
                self.assertEqual(read_element_marks(cv2.resize(frame, size)), expected)

    def test_boss_labels_and_shield_prompt(self):
        # 含击破瞬间尚未消失的 F 徽章，以及回光遮住 BREAK 尾字的画面。
        expected = [BossState(), BossState(), BossState(can_break_shield=True), BossState(fury=True),
                    BossState(broken=True), BossState(broken=True), BossState(broken=True)]
        bars = hud_frames("boss_states.png", len(expected), 640, 72)
        prompts = hud_frames("shield_prompts.png", len(expected), 1005, 389)
        for bar, prompt, state in zip(bars, prompts, expected, strict=True):
            for size in [(1280, 720), (1920, 1080), (2560, 1440)]:
                with self.subTest(state=state, size=size):
                    self.assertEqual(read_boss_state(cv2.resize(bar | prompt, size)), state)
                    self.assertEqual(read_boss_state(cv2.resize(prompt, size)), BossState())
            if state.can_break_shield:
                for top, bottom in [(420, 480), (500, 519)]:
                    incomplete = bar | prompt
                    incomplete[top:bottom, 1033:1093] = 0
                    self.assertFalse(read_boss_state(incomplete).can_break_shield)
        self.assertEqual(read_boss_state(None), BossState())

    def test_energy_rings_and_skill_cooldown(self):
        keys = ("r", "e", "q")
        states = [(True, True, True), (False, False, True), (False, True, False), (False, False, False)]
        for frame, expected in zip(hud_frames("skills.png", 4, 1584, 938), states, strict=True):
            for size in [(1280, 720), (1920, 1080), (2560, 1440)]:
                with self.subTest(expected=expected, size=size):
                    resized = cv2.resize(frame, size)
                    self.assertEqual(tuple(skill_ready(resized, key) for key in keys), expected)

    def test_partially_filled_fan_and_bonded_fan(self):
        for index, frame in enumerate(hud_frames("fan_states.png", 4, 1100, 650)):
            for size in [(1280, 720), (1920, 1080), (2560, 1440)]:
                with self.subTest(index=index, size=size):
                    # WGC 的 BGRA 与 BitBlt 的 BGR 使用同一套判据。
                    reading = read_xiaoyu_fan(cv2.cvtColor(cv2.resize(frame, size), cv2.COLOR_BGR2BGRA))
                    self.assertIsNotNone(reading)
                    self.assertEqual(reading.bonded, index >= 2)
                    if index == 3:
                        self.assertLess(reading.angle, 30)
        self.assertIsNone(read_xiaoyu_fan(None))

    def test_timer_with_narrow_digits_and_absent_hud(self):
        for frame in hud_frames("timers.png", 3, 835, 146):
            self.assertTrue(battle_visible(frame))
            self.assertTrue(battle_visible(cv2.resize(frame, (1280, 720))))
        self.assertFalse(battle_visible(np.zeros((1080, 1920, 3), np.uint8)))
        self.assertFalse(battle_visible(None))

    def test_enemy_and_boss_health_bars_without_timer(self):
        for name, x, y in [("enemy_bar.png", 936, 440), ("boss_bar.png", 643, 82)]:
            with self.subTest(name=name):
                frame, = hud_frames(name, 1, x, y)
                self.assertTrue(battle_visible(frame))
                self.assertTrue(battle_visible(cv2.resize(frame, (1280, 720))))

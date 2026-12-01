import unittest
from unittest.mock import Mock, patch

from src.char.base_char import BaseChar
from src.char.metsa import Metsa
from src.char.mitty import Mitty
from src.char.morwyn import Morwyn
from src.combat.combat import NotInCombatException
from src.combat.default_scheduler import DefaultScheduler
from src.combat.team_manager import TeamSlot
from tests.test_combat_framework import make_combat


class TestMorwynTeam(unittest.TestCase):
    def test_morwyn_burst_rotation_uses_single_e_charges_around_r(self):
        combat = make_combat()
        combat.team_manager.factory.default_char_cls = Morwyn
        self.assertTrue(combat.in_combat())
        task = combat.task
        task.click = Mock()

        def ready(frame, key):
            if key == "e":
                # 模拟 2 层充能：施放第 1 次 E 后图标依然处于就绪状态
                return True
            return key not in task.sent_keys

        with patch("src.char.base_char.skill_ready", side_effect=ready):
            DefaultScheduler(combat).step()

        self.assertEqual(task.sent_keys, ["q", "e", "r", "e", "2"])
        self.assertEqual(task.click.call_count, 9)
        for call in task.click.call_args_list:
            self.assertEqual(call.kwargs.get("down_time"), Morwyn.ATTACK_DOWN_TIME)

    def test_morwyn_sustain_rotation_spends_two_e_and_finishes_five_hit_combo(self):
        combat = make_combat()
        combat.team_manager.factory.default_char_cls = Morwyn
        self.assertTrue(combat.in_combat())
        task = combat.task
        task.click = Mock()

        def ready(frame, key):
            if key == "r":
                return False
            if key == "e":
                return True
            return key not in task.sent_keys

        with patch("src.char.base_char.skill_ready", side_effect=ready):
            DefaultScheduler(combat).step()

        self.assertEqual(task.sent_keys, ["q", "e", "e", "2"])
        self.assertEqual(task.click.call_count, 11)

    def test_morwyn_stops_on_external_switch_or_combat_end(self):
        for end_battle in (False, True):
            with self.subTest(end_battle=end_battle):
                combat = make_combat()
                combat.team_manager.factory.default_char_cls = Morwyn
                self.assertTrue(combat.in_combat())
                task = combat.task

                def interrupt(**kwargs):
                    if end_battle:
                        task.battle_visible = False
                    else:
                        task.hud = (True, 2, 3)

                task.click = Mock(side_effect=interrupt)
                with patch("src.char.base_char.skill_ready", return_value=False):
                    if end_battle:
                        with self.assertRaises(NotInCombatException):
                            DefaultScheduler(combat).step()
                    else:
                        DefaultScheduler(combat).step()

                task.click.assert_called_once()
                self.assertEqual(task.sent_keys, [])
                self.assertLess(combat.chars[0].last_perform_end, 0)

    def test_morwyn_follows_every_teammate_each_round_from_any_slot_and_opener(self):
        for size in (1, 2, 3):
            for morwyn_slot in range(size):
                for opener in range(size):
                    with self.subTest(size=size, morwyn=morwyn_slot, opener=opener):
                        combat = make_combat()
                        combat.task.hud = (True, opener, size)
                        slots = [TeamSlot() for _ in range(size)]
                        slots[morwyn_slot] = TeamSlot(char_name="Morwyn", similarity=1)
                        combat.team_manager.observe = Mock(return_value=slots)
                        turns = []

                        def act(char):
                            turns.append(char.index)
                            if len(turns) == size * 3:
                                char.task.battle_visible = False

                        with (patch.object(BaseChar, "do_perform", act),
                              patch.object(Morwyn, "do_perform", act)):
                            self.assertTrue(combat.combat_once())
                        for start in range(0, len(turns), size):
                            self.assertCountEqual(turns[start:start + size], range(size))
                            self.assertEqual(turns[start + size - 1], morwyn_slot)
                        if opener != morwyn_slot:
                            self.assertEqual(turns[0], opener)

    def test_metsa_casts_rotation_then_heavy_attack(self):
        combat = make_combat()
        combat.team_manager.factory.default_char_cls = Metsa
        self.assertTrue(combat.in_combat())
        task = combat.task
        events = []

        orig_send_key = task.send_key

        def record_key(key):
            events.append(key)
            orig_send_key(key)

        task.send_key = record_key
        task.executor.interaction.mouse_down.side_effect = lambda key: events.append((key, task.now))
        task.executor.interaction.mouse_up.side_effect = lambda key: events.append((key, task.now))

        def ready(frame, key):
            return key not in task.sent_keys

        with patch("src.char.base_char.skill_ready", side_effect=ready):
            DefaultScheduler(combat).step()

        self.assertEqual(events[:3], ["r", "e", "q"])
        down, up, switch = events[3:]
        self.assertEqual((down[0], up[0], switch), ("left", "left", "2"))
        self.assertAlmostEqual(up[1] - down[1], Metsa.HEAVY_DOWN_TIME, delta=.051)

    def test_mitty_casts_skills_hold_attack_then_burst(self):
        combat = make_combat()
        combat.team_manager.factory.default_char_cls = Mitty
        self.assertTrue(combat.in_combat())
        task = combat.task
        events = []

        orig_send_key = task.send_key

        def record_key(key):
            events.append(key)
            orig_send_key(key)

        task.send_key = record_key
        task.executor.interaction.mouse_down.side_effect = lambda key: events.append((key, task.now))
        task.executor.interaction.mouse_up.side_effect = lambda key: events.append((key, task.now))

        def ready(frame, key):
            return key not in task.sent_keys

        with patch("src.char.base_char.skill_ready", side_effect=ready):
            DefaultScheduler(combat).step()

        self.assertEqual(events[:2], ["e", "q"])
        down, up, burst, switch = events[2:]
        self.assertEqual((down[0], up[0], burst, switch), ("left", "left", "r", "2"))
        self.assertAlmostEqual(up[1] - down[1], Mitty.HOLD_ATTACK_TIME, delta=.051)

    def test_morwyn_team_runs_metsa_mitty_morwyn_even_when_slotted_morwyn_mitty_metsa(self):
        combat = make_combat()
        combat.task.hud = (True, 0, 3)
        slots = [
            TeamSlot(char_name="Morwyn", similarity=1),
            TeamSlot(char_name="Mitty", similarity=1),
            TeamSlot(char_name="Metsa", similarity=1),
        ]
        combat.team_manager.observe = Mock(return_value=slots)
        order = []

        def record_turn(char):
            order.append(type(char).__name__)
            if len(order) == 6:
                char.task.battle_visible = False

        with (patch.object(Metsa, "do_perform", record_turn),
              patch.object(Mitty, "do_perform", record_turn),
              patch.object(Morwyn, "do_perform", record_turn)):
            self.assertTrue(combat.combat_once())

        self.assertEqual(order, ["Metsa", "Mitty", "Morwyn", "Metsa", "Mitty", "Morwyn"])


if __name__ == "__main__":
    unittest.main()

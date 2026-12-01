import unittest
from unittest.mock import Mock

from src.core.base_game_task import BaseGameTask
from src.data.page import PageNotFoundError


class TestMainRecovery(unittest.TestCase):
    def test_stops_after_first_handled_popup(self):
        task = object.__new__(BaseGameTask)
        task.ui_ensure = Mock(side_effect=PageNotFoundError())
        task.handle_login = Mock(return_value=False)
        task.handle_confirm = Mock(return_value=True)
        task.handle_claim_popup = Mock()
        task.sleep = Mock()
        task.back = Mock()
        self.assertFalse(task._ensure_main(True))
        task.handle_claim_popup.assert_not_called()
        task.back.assert_not_called()

    def test_unknown_page_uses_back_when_nothing_handled(self):
        task = object.__new__(BaseGameTask)
        task.ui_ensure = Mock(side_effect=PageNotFoundError())
        task.handle_login = Mock(return_value=False)
        task.handle_confirm = Mock(return_value=False)
        task.handle_claim_popup = Mock(return_value=False)
        task.sleep = Mock()
        task.back = Mock()
        self.assertFalse(task._ensure_main(True))
        task.back.assert_called_once_with()

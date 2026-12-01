from functools import wraps

_PATCH_INSTALLED = False


def install_task_config_lock_patch():
    """Lock running task settings while allowing opted-in forms to be inspected."""
    global _PATCH_INSTALLED
    if _PATCH_INSTALLED:
        return

    from ok.ui.qt.tasks.tasks_page import TaskDetail

    from src.gui.collapsible_text_editor import CollapsibleTextEditor

    original_refresh = TaskDetail.refresh

    @wraps(original_refresh)
    def refresh(self):
        original_refresh(self)
        if self.task is None or self.form is None:
            return
        if getattr(self.task, "view_config_while_running", False):
            # 触发任务在两次检测之间也保持只读，暂停执行器后恢复编辑。
            locked = (self.task.enabled or self.task.running) and not self.task.executor.paused
            for row in self.form.config_widgets:
                if isinstance(row, CollapsibleTextEditor):
                    row.text_edit.setReadOnly(locked)
                else:
                    row.setEnabled(not locked)
        else:
            locked = self.task.running
            self.form.setEnabled(not locked)
        self.reset_button.setEnabled(not locked)

    TaskDetail.refresh = refresh
    _PATCH_INSTALLED = True

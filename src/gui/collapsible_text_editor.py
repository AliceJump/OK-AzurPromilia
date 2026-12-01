"""带折叠标题的多行设置项，沿用框架文本编辑器的保存和重置行为。"""

from ok.ui.qt.tasks.config_editors import TextEditEditor
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSizePolicy, QToolButton


class CollapsibleTextEditor(TextEditEditor):
    def __init__(self, description, config, key):
        super().__init__(description, config, key)
        self.header = QToolButton(self)
        self.header.setText(self.title_label.text())
        self.header.setAccessibleName(self.title_label.text())
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setAutoRaise(True)
        self.header.setCheckable(True)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        # 框架默认将文本框放在固定宽度的右栏；折叠项改为在标题下面使用整行。
        row = self.layout()
        column = row.itemAt(0).layout()
        self._control_box.removeWidget(self.text_edit)
        row.removeItem(self._control_box)
        self.text_edit.setMinimumWidth(0)
        self.text_edit.setMaximumWidth(self.maximumWidth())
        column.replaceWidget(self.title_label, self.header)
        column.setAlignment(self.header, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(self.text_edit)
        self.title_label.hide()
        self.header.toggled.connect(self._set_expanded)
        self._set_expanded(False)

    def _set_expanded(self, expanded):
        self.header.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.description_label.setVisible(expanded and bool(self.description_label.text()))
        self.text_edit.setVisible(expanded)
        if not expanded:
            # SettingRow 记录了展开时换行文本的最小高度；收起后它不再按宽度计算高度。
            self.setMinimumHeight(0)
        self.updateGeometry()

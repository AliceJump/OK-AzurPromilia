"""识别大世界选中交互行上的镐头和斧头。"""

from enum import StrEnum

import cv2
import numpy as np


class GatheringTool(StrEnum):
    MINING = "mining"
    LOGGING = "logging"


def detect_gathering_tool(icon_region: np.ndarray) -> GatheringTool | None:
    """按选中行浅底上的深蓝轮廓区分两种工具。"""
    if icon_region.size == 0:
        return None

    icon = cv2.resize(icon_region[:, :, :3], (45, 44), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(icon, cv2.COLOR_BGR2HSV)
    if np.count_nonzero(hsv[:, :, 2] >= 200) < icon.shape[0] * icon.shape[1] * 0.58:
        return None

    mask = cv2.inRange(hsv, (98, 56, 90), (122, 163, 204))
    x, y, width, height = cv2.boundingRect(mask)
    if not (17 <= width <= 31 and 17 <= height <= 31
            and abs(x + width / 2 - 22.5) <= 7 and abs(y + height / 2 - 22) <= 7):
        return None

    silhouette = mask[y:y + height, x:x + width].astype(np.float32) / 255
    cells = cv2.resize(silhouette, (4, 4), interpolation=cv2.INTER_AREA)

    # 镐头的头部向左下弯，右下细柄与斧头的左下柄方向相反。
    if (cells[0, 2] >= 0.40 and cells[1, 1] >= 0.55 and cells[2, 0] >= 0.28
            and cells[1, 3] <= 0.23 and cells[3, 3] >= 0.32
            and cells[3, 0] <= 0.23 and cells[3, 1] <= 0.18):
        return GatheringTool.MINING

    # 斧头中部靠右是宽刃，左下是柄，右下的边角留空。
    if (cells[1, 2] >= 0.58 and cells[1, 3] >= 0.56 and cells[2, 2] >= 0.44
            and cells[1, 0] <= 0.20 and cells[3, 0] >= 0.27
            and cells[3, 2] <= 0.24 and cells[3, 3] <= 0.20):
        return GatheringTool.LOGGING

    return None

"""统一异常类型：上层按类型决定降级与提示，不再靠字符串匹配。

    ConfigError  配置缺失或非法 → 提示改哪个字段
    FetchError   拉取通道没拿到内容 → 提示换通道
    ScoreError   终筛全部失败 → 触发降级
    AlreadyRunning 已有任务在跑 → 接口返回 409
"""

from __future__ import annotations


class AIReaderError(Exception):
    """所有可预期错误的基类。"""


class ConfigError(AIReaderError):
    """配置缺失或非法。"""


class FetchError(AIReaderError):
    """拉取通道未产出候选。"""


class ScoreError(AIReaderError):
    """终筛未产出有效评分。"""


class AlreadyRunning(AIReaderError):
    """已有任务在运行。"""

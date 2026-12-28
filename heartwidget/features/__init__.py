"""监测面板功能域：目录 + 配置存储 + 运行时引擎导出。"""

from ..glb_model import load_glb_model as _load_glb_model
from .catalog import (
    FEATURES, FEATURES_BY_ID, FEATURE_BUNDLES, GAME_BUNDLE, HRV_BUNDLE, LISTED_FEATURES,
    SIMPLE_FEATURES, TASK_BUNDLE, WORK_BUNDLE, FeatureSpec, ParamSpec, bundle_members,
    display_number, feature_spec, hrv_metric_spec,
)
from .runtime import MODE_GAME, MODE_NORMAL, MODE_WORK, MonitorRuntime, MonitorSnapshot
from .activity_detect import ActivityDetector, ActivitySnapshot, ForegroundInfo, InputInfo
from .store import FeatureStore


def load_glb_model(path=None):
    """兼容入口：转调中性 glb_model 解析器，不加载 UI。"""
    return _load_glb_model(path)


__all__ = [
    "FEATURES", "FEATURES_BY_ID", "FEATURE_BUNDLES", "GAME_BUNDLE", "HRV_BUNDLE",
    "WORK_BUNDLE", "TASK_BUNDLE", "LISTED_FEATURES", "SIMPLE_FEATURES", "FeatureSpec", "ParamSpec",
    "bundle_members", "display_number", "feature_spec", "hrv_metric_spec", "FeatureStore",
    "MonitorRuntime", "MonitorSnapshot", "MODE_NORMAL", "MODE_WORK", "MODE_GAME",
    "ActivityDetector", "ActivitySnapshot", "ForegroundInfo", "InputInfo",
    "load_glb_model",
]
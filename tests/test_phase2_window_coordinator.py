"""阶段 2 第二步：WindowCoordinator 窗口协调逻辑独立测试。

全部使用内存 Fake 窗口/配置与 tmp_path 合成配置路径，不启动真实 GUI、BLE、MCI，
也不访问真实用户数据或配置。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from heartwidget.application.window_coordinator import WindowCoordinator


@dataclass
class FakeCfg:
    name: str


class _FakeChild:
    def __init__(self):
        self.raised = 0
        self.activated = 0

    def raise_(self):
        self.raised += 1

    def activateWindow(self):
        self.activated += 1


@pytest.fixture
def env(monkeypatch, tmp_path):
    """构造隔离的窗口协调环境：Fake 窗口/配置、临时 cfg_path、patch 全部 UI 类与布局函数。"""
    import heartwidget.ui.dialogs.music_logic_dialog as music_mod
    import heartwidget.ui.dialogs.placement as placement_mod
    import heartwidget.ui.dialogs.presets_dialog as presets_mod
    import heartwidget.ui.dialogs.settings_dialog as settings_mod

    cfg_base = FakeCfg("base")
    cfg_alt = FakeCfg("alt")
    cfg_path = tmp_path / "background.ini"
    events = []
    placement_calls = []

    class FakeWindow:
        def __init__(self, cfg):
            self.cfg = cfg
            self._cfg = cfg
            self._preview_cfg = None
            self.preview_listeners = []
            self.quit_count = 0
            self.minimized = False
            self.visible = True
            self.show_normal_count = 0
            self.show_count = 0
            self.raise_count = 0
            self.activate_count = 0

        @property
        def committed_cfg(self):
            return self._cfg

        def add_preview_listener(self, callback):
            self.preview_listeners.append(callback)
            events.append(("window.add_preview_listener", callback))

        def quit_now(self):
            self.quit_count += 1
            events.append(("window.quit_now",))

        def isMinimized(self):
            return self.minimized

        def isVisible(self):
            return self.visible

        def showNormal(self):
            self.minimized = False
            self.show_normal_count += 1
            events.append(("window.showNormal",))

        def show(self):
            self.visible = True
            self.show_count += 1
            events.append(("window.show",))

        def raise_(self):
            self.raise_count += 1
            events.append(("window.raise",))

        def activateWindow(self):
            self.activate_count += 1
            events.append(("window.activate",))

    class FakeSettings:
        instances = []

        def __init__(self, window, cfg, host, cfg_path):
            self.window = window
            self.cfg = cfg
            self.host = host
            self.cfg_path = cfg_path
            self.visible = False
            self.raised = 0
            self.activated = 0
            self.closed = 0
            self.child = None
            self.secondary = []
            self.secondary_error = False
            self.close_raises = False
            self.is_visible_raises = False
            FakeSettings.instances.append(self)
            events.append(("settings.init", self))

        def show(self):
            self.visible = True
            events.append(("settings.show", self))

        def isVisible(self):
            if self.is_visible_raises:
                raise RuntimeError("settings gone")
            return self.visible

        def raise_(self):
            self.raised += 1
            events.append(("settings.raise", self))

        def activateWindow(self):
            self.activated += 1
            events.append(("settings.activate", self))

        def active_child(self):
            return self.child

        def secondary_windows(self):
            if self.secondary_error:
                raise RuntimeError("secondary gone")
            return list(self.secondary)

        def close(self):
            self.closed += 1
            events.append(("settings.close", self))
            if self.close_raises:
                raise RuntimeError("settings close failed")
            self.visible = False

    class FakeMusic:
        instances = []

        def __init__(self, window, host):
            self.window = window
            self.host = host
            self.visible = False
            self.raised = 0
            self.activated = 0
            self.closed = 0
            self.close_raises = False
            self.is_visible_raises = False
            FakeMusic.instances.append(self)
            events.append(("music.init", self))

        def show(self):
            self.visible = True
            events.append(("music.show", self))

        def isVisible(self):
            if self.is_visible_raises:
                raise RuntimeError("music gone")
            return self.visible

        def raise_(self):
            self.raised += 1
            events.append(("music.raise", self))

        def activateWindow(self):
            self.activated += 1
            events.append(("music.activate", self))

        def close(self):
            self.closed += 1
            events.append(("music.close", self))
            if self.close_raises:
                raise RuntimeError("music close failed")
            self.visible = False

    class FakePresets:
        instances = []

        def __init__(self, window, host, cfg_path):
            self.window = window
            self.host = host
            self.cfg_path = cfg_path
            self.visible = False
            self.raised = 0
            self.activated = 0
            self.closed = 0
            self.close_raises = False
            self.is_visible_raises = False
            FakePresets.instances.append(self)
            events.append(("presets.init", self))

        def show(self):
            self.visible = True
            events.append(("presets.show", self))

        def isVisible(self):
            if self.is_visible_raises:
                raise RuntimeError("presets gone")
            return self.visible

        def raise_(self):
            self.raised += 1
            events.append(("presets.raise", self))

        def activateWindow(self):
            self.activated += 1
            events.append(("presets.activate", self))

        def close(self):
            self.closed += 1
            events.append(("presets.close", self))
            if self.close_raises:
                raise RuntimeError("presets close failed")
            self.visible = False

    class FakeSpark:
        instances = []

        def __init__(self, cfg_provider):
            self.cfg_provider = cfg_provider
            self.visible = False
            self.shown_below = []
            self.closed = 0
            self.raised = 0
            self.activated = 0
            self.refresh_count = 0
            self.close_raises = False
            self.is_visible_raises = False
            self.show_below_raises = False
            FakeSpark.instances.append(self)
            events.append(("spark.init", self))

        def refresh_frame_views(self):
            self.refresh_count += 1
            events.append(("spark.refresh", self))

        def isVisible(self):
            if self.is_visible_raises:
                raise RuntimeError("spark gone")
            return self.visible

        def show_below(self, main_window, *, beside=None):
            if self.show_below_raises:
                raise RuntimeError("spark show failed")
            self.visible = True
            self.shown_below.append((main_window, beside))
            events.append(("spark.show_below", main_window))

        def raise_(self):
            self.raised += 1
            events.append(("spark.raise", self))

        def activateWindow(self):
            self.activated += 1
            events.append(("spark.activate", self))

        def close(self):
            self.closed += 1
            self.visible = False
            events.append(("spark.close", self))
            if self.close_raises:
                raise RuntimeError("spark close failed")

    class FakeSparkFactory:
        def __init__(self):
            self.instances = []
            self.calls = []
            self.show_below_raises = False

        def __call__(self, *, cfg_provider):
            self.calls.append(cfg_provider)
            spark = FakeSpark(cfg_provider)
            spark.show_below_raises = self.show_below_raises
            self.instances.append(spark)
            return spark

    spark_factory = FakeSparkFactory()

    def fake_layout_right_chain(window, dialogs, gap=0):
        placement_calls.append(("layout_right_chain", window, list(dialogs), gap))

    def fake_place_beside(anchor, dlg):
        placement_calls.append(("place_beside", anchor, dlg))

    def fake_rightmost_visible(candidates, fallback=None):
        placement_calls.append(("rightmost_visible", list(candidates), fallback))
        for candidate in candidates:
            if candidate is None:
                continue
            is_visible = getattr(candidate, "isVisible", None)
            if callable(is_visible):
                try:
                    if not is_visible():
                        continue
                except RuntimeError:
                    continue
            return candidate
        return fallback

    monkeypatch.setattr(settings_mod, "SettingsDialog", FakeSettings)
    monkeypatch.setattr(music_mod, "MusicLogicDialog", FakeMusic)
    monkeypatch.setattr(presets_mod, "PresetsDialog", FakePresets)
    monkeypatch.setattr(placement_mod, "layout_right_chain", fake_layout_right_chain)
    monkeypatch.setattr(placement_mod, "place_beside", fake_place_beside)
    monkeypatch.setattr(placement_mod, "rightmost_visible", fake_rightmost_visible)

    window = FakeWindow(cfg_base)
    coordinator = WindowCoordinator(
        window,
        cfg_path=cfg_path,
        spark_window_factory=spark_factory,
    )
    return SimpleNamespace(
        window=window,
        coordinator=coordinator,
        cfg_base=cfg_base,
        cfg_alt=cfg_alt,
        cfg_path=cfg_path,
        tmp_path=tmp_path,
        events=events,
        placement_calls=placement_calls,
        settings_instances=FakeSettings.instances,
        music_instances=FakeMusic.instances,
        presets_instances=FakePresets.instances,
        spark_instances=FakeSpark.instances,
        spark_factory=spark_factory,
    )


def test_open_settings_selects_base_config_layout_and_reuses(env):
    window = env.window
    window._cfg = env.cfg_alt
    window._preview_cfg = None

    env.coordinator.open_settings()

    assert len(env.settings_instances) == 1
    first = env.settings_instances[0]
    assert first.window is window
    assert first.host is window
    assert first.cfg is env.cfg_alt
    assert first.cfg_path == env.cfg_path
    assert first.visible
    assert first.raised == 1
    assert first.activated == 1
    assert ("layout_right_chain", window, [first], 10) in env.placement_calls
    order = [entry[0] for entry in env.events if entry[1] is first]
    assert order == ["settings.init", "settings.show", "settings.raise", "settings.activate"]

    # 关闭后再次打开；预览态存在时仍读取已提交配置 window.committed_cfg
    env.coordinator.close_settings_panel()
    assert first.closed == 1
    assert not first.visible
    window._preview_cfg = env.cfg_base
    env.coordinator.open_settings()
    assert len(env.settings_instances) == 2
    assert env.settings_instances[1].cfg is env.cfg_alt


def test_open_settings_mutex_and_existing_child_raise(env):
    window = env.window
    env.coordinator.open_presets()
    preset = env.presets_instances[0]
    env.coordinator.open_spark()
    spark = env.spark_instances[0]

    env.coordinator.open_settings()

    assert preset.closed == 1
    assert not preset.visible
    assert spark.closed == 1
    assert not spark.visible
    assert len(env.settings_instances) == 1
    settings = env.settings_instances[0]
    assert settings.visible
    assert settings.raised == 1
    assert settings.activated == 1

    # 已有可见设置窗：有 active_child 时只抬起最子页面
    child = _FakeChild()
    settings.child = child
    env.coordinator.open_settings()
    assert len(env.settings_instances) == 1
    assert child.raised == 1
    assert child.activated == 1
    assert settings.raised == 1
    assert settings.activated == 1

    # 无子页面时抬起主设置窗
    settings.child = None
    env.coordinator.open_settings()
    assert settings.raised == 2
    assert settings.activated == 2

    # 关闭设置面板后再打开会创建新实例
    env.coordinator.close_settings_panel()
    env.coordinator.open_settings()
    assert len(env.settings_instances) == 2


def test_open_music_logic_lazy_dialog_placement_and_reuse(env):
    window = env.window
    env.coordinator.open_settings()
    settings = env.settings_instances[0]
    extra = object()
    settings.secondary = [extra]

    dlg = env.coordinator.open_music_logic()

    assert dlg is env.music_instances[0]
    assert dlg.window is window
    assert dlg.host is window
    assert dlg.visible
    assert dlg.raised == 1
    assert dlg.activated == 1
    rightmost = [call for call in env.placement_calls if call[0] == "rightmost_visible"]
    assert rightmost == [("rightmost_visible", [settings, window, extra], window)]
    assert ("place_beside", settings, dlg) in env.placement_calls
    order = [entry[0] for entry in env.events if entry[1] is dlg]
    assert order == ["music.init", "music.show", "music.raise", "music.activate"]

    # 复用可见实例并抬到最前
    again = env.coordinator.open_music_logic()
    assert again is dlg
    assert len(env.music_instances) == 1
    assert dlg.raised == 2
    assert dlg.activated == 2

    # secondary_windows 的 RuntimeError 被吞掉，仍能创建新实例
    env.coordinator.close_music_logic()
    assert dlg.closed == 1
    settings.secondary_error = True
    new_dlg = env.coordinator.open_music_logic()
    assert new_dlg is not dlg
    assert len(env.music_instances) == 2
    assert env.music_instances[-1] is new_dlg


def test_open_presets_mutex_placement_and_reuse(env):
    window = env.window
    env.coordinator.open_settings()
    settings = env.settings_instances[0]

    env.coordinator.open_presets()

    assert settings.closed == 1
    assert not settings.visible
    assert len(env.presets_instances) == 1
    preset = env.presets_instances[0]
    assert preset.window is window
    assert preset.host is window
    assert preset.cfg_path == env.cfg_path
    assert preset.visible
    assert preset.raised == 1
    assert preset.activated == 0
    assert ("place_beside", window, preset) in env.placement_calls
    order = [entry[0] for entry in env.events if entry[1] is preset]
    assert order == ["presets.init", "presets.show", "presets.raise"]

    env.coordinator.open_presets()
    assert env.presets_instances == [preset]
    assert preset.raised == 2
    assert preset.activated == 1

    # 设置与预设互斥：打开设置会关闭预设
    env.coordinator.open_settings()
    assert preset.closed == 1
    assert not preset.visible


def test_open_spark_factory_listener_reuse_and_close(env):
    window = env.window
    env.coordinator.open_settings()
    settings = env.settings_instances[0]

    env.coordinator.open_spark()

    assert settings.closed == 1
    assert len(env.spark_factory.calls) == 1
    cfg_provider = env.spark_factory.calls[0]
    assert cfg_provider() is env.cfg_base
    window.cfg = env.cfg_alt
    assert cfg_provider() is env.cfg_alt  # 动态读取 window.cfg，而非快照

    spark = env.spark_instances[0]
    assert spark.cfg_provider is cfg_provider
    assert len(window.preview_listeners) == 1
    window.preview_listeners[0]()
    assert spark.refresh_count == 1
    assert spark.shown_below == [(window, None)]
    assert ("spark.show_below", window) in env.events

    # 已有可见实例：抬起并激活，不重建、不再 show_below
    env.coordinator.open_spark()
    assert len(env.spark_instances) == 1
    assert spark.raised == 1
    assert spark.activated == 1
    assert len(spark.shown_below) == 1

    # close_spark_panel 仅关闭但保留实例，下次复用并 show_below
    env.coordinator.close_spark_panel()
    assert spark.closed == 1
    assert not spark.visible
    env.coordinator.open_spark()
    assert len(env.spark_instances) == 1
    assert len(env.spark_factory.calls) == 1
    assert len(spark.shown_below) == 2

    # close_secondary_windows 清理引用后再次打开必须创建新实例
    env.coordinator.close_secondary_windows()
    assert spark.closed == 2
    env.coordinator.open_spark()
    assert len(env.spark_factory.calls) == 2
    assert len(env.spark_instances) == 2
    assert env.spark_instances[1].shown_below == [(window, None)]


def test_close_secondary_windows_closes_and_clears_all(env):
    env.coordinator.open_music_logic()
    env.coordinator.open_presets()
    env.coordinator.open_spark()

    music = env.music_instances[0]
    preset = env.presets_instances[0]
    spark = env.spark_instances[0]
    music.close_raises = True
    spark.close_raises = True

    env.coordinator.close_secondary_windows()

    assert music.closed == 1
    assert preset.closed == 1
    assert spark.closed == 1
    assert not preset.visible
    # 字典已清空：重新打开创建新实例
    env.coordinator.open_music_logic()
    env.coordinator.open_spark()
    assert len(env.music_instances) == 2
    assert len(env.spark_instances) == 2


def test_spark_runtime_error_paths_drop_stale_instance(env):
    env.coordinator.open_spark()
    first = env.spark_instances[0]

    # close_spark_panel 中 isVisible 抛 RuntimeError：丢弃旧实例
    first.is_visible_raises = True
    env.coordinator.close_spark_panel()
    env.coordinator.open_spark()
    assert len(env.spark_instances) == 2
    second = env.spark_instances[1]
    assert second.visible

    # open_spark 中旧实例 isVisible 抛 RuntimeError：丢弃并创建新实例
    second.is_visible_raises = True
    env.coordinator.open_spark()
    assert len(env.spark_instances) == 3
    assert env.spark_instances[2].visible


def test_request_close_activate_existing_and_late_window_binding(env):
    window = env.window
    coordinator = env.coordinator

    coordinator.request_close_window()
    assert window.quit_count == 1

    calls = []
    coordinator.bind_close_handlers(
        request_close=lambda: calls.append("request_close"),
        show_from_tray=lambda: calls.append("show_from_tray"),
    )
    coordinator.request_close_window()
    assert calls == ["request_close"]
    assert window.quit_count == 1

    # 已绑定 CloseCoordinator.show_from_tray 时直接成功返回
    coordinator.activate_existing()
    assert calls == ["request_close", "show_from_tray"]
    assert window.raise_count == 0
    assert window.activate_count == 0

    # show_from_tray 抛异常时回退到最小化窗口恢复流程
    def fail_show_from_tray():
        calls.append("show_from_tray_failed")
        raise RuntimeError("tray unavailable")

    coordinator.bind_close_handlers(
        request_close=lambda: calls.append("request_close"),
        show_from_tray=fail_show_from_tray,
    )
    window.minimized = True
    window.visible = False
    coordinator.activate_existing()
    assert calls == ["request_close", "show_from_tray", "show_from_tray_failed"]
    assert window.show_normal_count == 1
    assert window.show_count == 0
    assert window.raise_count == 1
    assert window.activate_count == 1

    # 未最小化但不可见：show() 后 raise/activate
    window.minimized = False
    window.visible = False
    coordinator.bind_close_handlers()
    coordinator.activate_existing()
    assert window.show_count == 1
    assert window.raise_count == 2
    assert window.activate_count == 2

    # 已可见：仅 raise/activate
    window.visible = True
    coordinator.activate_existing()
    assert window.show_count == 1
    assert window.raise_count == 3
    assert window.activate_count == 3

    # 支持先构造空窗口的协调器，再绑定窗口
    late = WindowCoordinator(
        cfg_path=env.cfg_path,
        spark_window_factory=env.spark_factory,
    )
    assert late.window is None
    late.activate_existing()  # 尚未绑定窗口时不抛异常
    late.bind_window(window)
    assert late.window is window


def test_close_settings_panel_swallows_close_error_and_clears_reference(env):
    coordinator = env.coordinator
    coordinator.open_settings()
    settings = env.settings_instances[0]
    settings.close_raises = True

    coordinator.close_settings_panel()

    assert settings.closed == 1
    assert "settings" not in coordinator._dialogs
    coordinator.open_settings()
    assert len(env.settings_instances) == 2
    assert coordinator._dialogs["settings"] is env.settings_instances[1]


def test_close_music_logic_swallows_close_error_and_clears_reference(env):
    coordinator = env.coordinator
    coordinator.open_music_logic()
    music = env.music_instances[0]
    music.close_raises = True

    coordinator.close_music_logic()

    assert music.closed == 1
    assert "music" not in coordinator._dialogs
    fresh = coordinator.open_music_logic()
    assert len(env.music_instances) == 2
    assert fresh is env.music_instances[1]
    assert fresh.visible


def test_open_settings_continues_when_old_presets_close_raises(env):
    coordinator = env.coordinator
    coordinator.open_presets()
    preset = env.presets_instances[0]
    preset.close_raises = True

    coordinator.open_settings()

    assert preset.closed == 1
    assert "presets" not in coordinator._dialogs
    assert len(env.settings_instances) == 1
    settings = env.settings_instances[0]
    assert settings.visible
    assert settings.raised == 1
    assert settings.activated == 1
    assert coordinator._dialogs["settings"] is settings
    assert ("layout_right_chain", env.window, [settings], 10) in env.placement_calls


def test_open_settings_is_visible_runtime_error_clears_stale_and_rebuilds(env):
    coordinator = env.coordinator
    coordinator.open_settings()
    stale = env.settings_instances[0]
    stale.is_visible_raises = True

    coordinator.open_settings()

    assert len(env.settings_instances) == 2
    fresh = env.settings_instances[1]
    assert fresh is not stale
    assert coordinator._dialogs["settings"] is fresh
    assert fresh.visible
    assert fresh.raised == 1
    assert fresh.activated == 1
    assert stale.raised == 1
    assert stale.activated == 1
    assert stale.closed == 0


def test_open_music_logic_is_visible_runtime_error_clears_stale_and_rebuilds(env):
    coordinator = env.coordinator
    coordinator.open_music_logic()
    stale = env.music_instances[0]
    stale.is_visible_raises = True

    fresh = coordinator.open_music_logic()

    assert len(env.music_instances) == 2
    assert fresh is env.music_instances[1]
    assert fresh is not stale
    assert coordinator._dialogs["music"] is fresh
    assert fresh.visible
    assert fresh.raised == 1
    assert fresh.activated == 1
    assert stale.raised == 1
    assert stale.activated == 1
    assert stale.closed == 0


def test_open_presets_is_visible_runtime_error_clears_stale_and_rebuilds(env):
    coordinator = env.coordinator
    coordinator.open_presets()
    stale = env.presets_instances[0]
    stale.is_visible_raises = True

    coordinator.open_presets()

    assert len(env.presets_instances) == 2
    fresh = env.presets_instances[1]
    assert fresh is not stale
    assert coordinator._dialogs["presets"] is fresh
    assert fresh.visible
    assert fresh.raised == 1
    assert fresh.activated == 0
    assert stale.raised == 1
    assert stale.closed == 0


def test_spark_show_below_runtime_error_on_reuse_drops_old_and_rebuilds(env):
    coordinator = env.coordinator
    coordinator.open_spark()
    first = env.spark_instances[0]
    coordinator.close_spark_panel()
    assert not first.visible
    assert first.shown_below == [(env.window, None)]

    first.show_below_raises = True
    coordinator.open_spark()

    assert len(env.spark_instances) == 2
    second = env.spark_instances[1]
    assert not first.visible
    assert first.shown_below == [(env.window, None)]
    assert second is coordinator._spark_holder.get("spark")
    assert second.visible
    assert second.shown_below == [(env.window, None)]


def test_spark_show_below_runtime_error_on_creation_propagates(env):
    coordinator = env.coordinator
    env.spark_factory.show_below_raises = True

    with pytest.raises(RuntimeError, match="spark show failed"):
        coordinator.open_spark()

    spark = env.spark_instances[0]
    assert spark.shown_below == []
    assert coordinator._spark_holder.get("spark") is spark

    # 与原始 app.py 一致：新实例先写入 spark_holder，再调用未被 try 包裹的 show_below；
    # 异常向上传播，但引用保留，下一次 open_spark 复用该实例。
    spark.show_below_raises = False
    env.spark_factory.show_below_raises = False
    coordinator.open_spark()
    assert len(env.spark_instances) == 1
    assert spark.shown_below == [(env.window, None)]
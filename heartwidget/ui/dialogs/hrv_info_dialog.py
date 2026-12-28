"""实时 HRV 计算 · 完整说明书窗口（单页固定内容）。

用户要求：在「全息数据展示」窗口点书本按钮后，不再“切一个指标换一份说明”，
而是打开同一份完整说明书：一个页面里列全 RMSSD、pNN50、SDNN、LF/HF、
呼吸频率五个指标的解释与用处，以及四个数据页面的含义、开关与判读提示。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QDialog

from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import draw_text, lin_grad, rgb
from ..theme import make_font
from .cyber_frame import build_cyber_backdrop, clip_cyber_surface, paint_cyber_frame
from .holo_paint import draw_close_button, draw_holo_title, draw_section_title

IW, IH = 620.0, 730.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_CLOSE_RECT = QRectF(IW - 50.0, 14.0, 28.0, 28.0)
_INTRO_RECT = QRectF(22.0, 60.0, IW - 44.0, 46.0)
_USAGE_RECT = QRectF(22.0, 556.0, IW - 44.0, 56.0)
_DISCLAIMER_RECT = QRectF(22.0, 620.0, IW - 44.0, 68.0)

_METRIC_COL_W = (IW - 44.0 - 10.0) / 2.0

# 五项实时指标：标题、副标题、解释与用处
METRIC_GUIDES: tuple[tuple[str, str, str], ...] = (
    (
        "RMSSD  ·  ms",
        "相邻 R-R 间期差值均方根",
        "主要反映副交感（迷走）神经张力：数值越高通常表示恢复越好、越放松；受呼吸、运动、情绪、咖啡因与睡眠影响，建议结合自己的连续基线看趋势。",
    ),
    (
        "pNN50  ·  %",
        "相邻 R-R 差值 > 50ms 的占比",
        "反映迷走神经调节活跃度：越高通常表示越放松、恢复越好；需要足够的 R-R 样本才稳定，短时波动或设备漏拍会明显影响数值。",
    ),
    (
        "SDNN  ·  ms",
        "R-R 间期标准差",
        "反映整体心率变异性与自主神经调节弹性：受统计时长影响较大，应在同一时间窗内与自己的长期趋势比较，而不是追求单次高低。",
    ),
    (
        "LF/HF",
        "低频 / 高频功率比",
        "常被用作交感—副交感平衡的粗略参考：比值偏高可提示偏紧张或兴奋，偏低可提示偏放松；个体差异大且易受呼吸影响，不宜单独判断好坏。",
    ),
    (
        "呼吸频率  ·  次/分",
        "由心率 / R-R 估算的呼吸节律",
        "帮助观察静息时呼吸是否偏快：成人静息常见约 12~20 次/分，运动、紧张或说话时会升高；仅为趋势参考，不是医疗诊断。",
    ),
)

# 四个数据页面说明
PAGE_GUIDES: tuple[tuple[str, str], ...] = (
    ("实时指标页", "顶部 5 个选项切换 RMSSD / pNN50 / SDNN / LF-HF / 呼吸频率；下方为当前指标的大数字、环形仪表、走势和四张对比卡。"),
    ("每日看板", "汇总当日平均心率、HRV、高压负荷与采样概览，用来快速了解今天的恢复、消耗和异常时段。"),
    ("长期趋势", "近 7 / 30 天按天聚合的 HRV 与心率变化，用来判断恢复是在持续变好、波动还是下滑。"),
    ("时段分布", "按小时或上午 / 下午 / 晚上统计心率区间占比，找出容易紧张、疲惫或恢复较好的时段。"),
)

# 开关与判读说明（2 条）
USAGE_NOTES: tuple[tuple[str, str], ...] = (
    ("开关与计算", "右上角开关默认关闭；关闭后停止 HRV 采集计算与页面刷新，打开后恢复实时计算，历史数据不受影响。"),
    ("近似与判读", "带「近似」标记表示设备未提供真实 R-R 间期，由心率推算，只适合看趋势；单次高低不必紧张，重点看自己连续多日基线。"),
)

# 免责声明（参考常见健康监测应用的非医疗器械声明写法）
DISCLAIMER_TITLE = "免责声明"
DISCLAIMER_TEXT = (
    "本工具不是医疗器械，所有数据与指标仅供日常健康趋势参考与自我管理，不构成医疗诊断、治疗建议或用药依据，"
    "不能替代专业医生的判断。设备读数与算法估算可能存在误差；若出现胸痛、心悸、晕厥、呼吸困难等不适，"
    "请立即停止并尽快就医。数据仅存储在本机 SQLite。"
)

ALL_MANUAL_TEXT = " ".join(
    [title + " " + sub + " " + body for title, sub, body in METRIC_GUIDES]
    + [t + " " + b for t, b in PAGE_GUIDES]
    + [t + " " + b for t, b in USAGE_NOTES]
    + [DISCLAIMER_TITLE + " " + DISCLAIMER_TEXT]
)


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def intro_rect() -> QRectF:
    return QRectF(_INTRO_RECT)


def usage_rect() -> QRectF:
    return QRectF(_USAGE_RECT)


def disclaimer_rect() -> QRectF:
    return QRectF(_DISCLAIMER_RECT)


def metric_rects() -> list[QRectF]:
    out: list[QRectF] = []
    for row in range(2):
        y = 134.0 + row * 100.0
        for col in range(2):
            out.append(QRectF(22.0 + col * (_METRIC_COL_W + 10.0), y, _METRIC_COL_W, 92.0))
    out.append(QRectF(22.0, 334.0, IW - 44.0, 62.0))
    return out


def page_rects() -> list[QRectF]:
    out: list[QRectF] = []
    for row in range(2):
        y = 426.0 + row * 64.0
        for col in range(2):
            out.append(QRectF(22.0 + col * (_METRIC_COL_W + 10.0), y, _METRIC_COL_W, 56.0))
    return out


class HrvInfoDialog(QDialog):
    """单页完整说明书：所有 HRV 指标与页面的解释集中在这一页，不随切换变化。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._hot = False
        self._drag = False
        self._drag_off = QPointF()
        self._bg = build_cyber_backdrop(IW, IH)
        self.setWindowTitle("实时 HRV 计算 · 完整说明书")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(IW), int(IH))
        self.setMouseTracking(True)

    # 内容固定：保留空实现兼容旧调用方，避免外部切换改写说明书内容
    def set_spec(self, *_args, **_kwargs) -> None:
        return

    # ------------------------------------------------------------------
    def _hit_at(self, pos: QPointF) -> str:
        if _CLOSE_RECT.contains(pos):
            return "close"
        return ""

    def _is_draggable(self, pos: QPointF) -> bool:
        return 4.0 <= pos.y() < 46.0 and not _CLOSE_RECT.contains(pos)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if self._is_draggable(pos):
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        if self._hit_at(pos) == "close":
            self.close()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        hot = _CLOSE_RECT.contains(pos)
        if hot != self._hot:
            self._hot = hot
            self.update()
        if hot:
            self.setCursor(Qt.PointingHandCursor)
        elif self._is_draggable(pos):
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot:
            self._hot = False
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        clip_cyber_surface(p, IW, IH)
        p.drawPixmap(0, 0, self._bg)
        paint_cyber_frame(p, IW, IH)
        self._paint_header(p)
        self._paint_intro(p)
        self._paint_metrics(p)
        self._paint_pages(p)
        self._paint_usage(p)
        draw_text(p, QRectF(22.0, 697.0, IW - 44.0, 18.0),
                  "Esc 关闭 · 拖动顶栏移动 · 切换指标或页面不会改变本说明书内容", 8.8,
                  rgb(124, 150, 186), families=_FAM, align=Qt.AlignCenter, elide=True)
        p.end()

    def _paint_header(self, p: QPainter) -> None:
        draw_holo_title(p, "HRV 完整说明书", 22.0, 13.0, 17.5, 90)
        draw_text(p, QRectF(236.0, 18.0, IW - 236.0 - 62.0, 16.0),
                  "实时 HRV 计算 · 全部指标与页面说明", 9.0, rgb(156, 194, 232), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
        draw_close_button(p, _CLOSE_RECT, hot=self._hot)
        # 顶部分隔线：统一中性 Token（两端渐隐），不再使用独立霓虹描边
        tk = current_tokens()
        line = QRectF(20.0, 52.0, IW - 40.0, 1.0)
        div_col = QColor(tk.border_strong)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(lin_grad(line, [
            (0.0, QColor(div_col.red(), div_col.green(), div_col.blue(), 0)),
            (0.22, div_col),
            (0.78, div_col),
            (1.0, QColor(div_col.red(), div_col.green(), div_col.blue(), 0)),
        ], 0.0))
        p.drawRect(line)
        p.restore()

    def _card(self, p: QPainter, rect: QRectF, role: str = "card", *,
              accent: QColor | str | None = None, glow: bool = False) -> None:
        """统一内部底板：填充、圆角、边框与透明度全部由当前 AuxVisualTokens 派生。

        角色分工：panel = 模块总览主面板；card = 指标/页面说明卡与免责声明卡；
        muted = 开关与判读说明（次级信息区）。不再接受调用方自带 fill / border。
        """
        tk = current_tokens()
        draw_aux_panel(p, rect, role=role, accent=accent, glow=glow, tokens=tk)

    def _wrapped(self, p: QPainter, rect: QRectF, text: str, px: float,
                 color=rgb(208, 226, 248), bold: bool = False) -> None:
        p.save()
        p.setFont(make_font(px, 0, bold=bold))
        p.setPen(color)
        p.drawText(rect, int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), text)
        p.restore()

    def _paint_intro(self, p: QPainter) -> None:
        r = _INTRO_RECT
        self._card(p, r, "panel")
        draw_text(p, QRectF(r.x() + 12.0, r.y() + 5.0, 110.0, 16.0),
                  "模块总览", 9.6, rgb(128, 232, 255), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        self._wrapped(p, QRectF(r.x() + 12.0, r.y() + 21.0, r.width() - 24.0, r.height() - 24.0),
                      "HRV（心率变异性）反映逐跳 R-R 间期的变化，用来观察自主神经恢复、压力与放松状态；"
                      "全息展示窗包含实时指标、每日看板、长期趋势和时段分布。", 8.9, rgb(212, 230, 250))

    def _paint_metrics(self, p: QPainter) -> None:
        draw_section_title(p, "全部实时指标 · 解释与用处", 22.0, 111.0, 0.0, 0)
        rects = metric_rects()
        for i, (title, sub, body) in enumerate(METRIC_GUIDES):
            r = rects[i]
            self._card(p, r, "card")
            if i < 4:
                draw_text(p, QRectF(r.x() + 10.0, r.y() + 6.0, r.width() - 20.0, 17.0),
                          title, 10.2, rgb(142, 232, 255), bold=True, families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                draw_text(p, QRectF(r.x() + 10.0, r.y() + 23.0, r.width() - 20.0, 13.0),
                          sub, 8.1, rgb(132, 160, 198), families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                self._wrapped(p, QRectF(r.x() + 10.0, r.y() + 38.0, r.width() - 20.0, r.height() - 42.0),
                              body, 8.5, rgb(208, 226, 248))
            else:
                draw_text(p, QRectF(r.x() + 10.0, r.y() + 6.0, 170.0, 17.0),
                          title, 10.2, rgb(142, 232, 255), bold=True, families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                draw_text(p, QRectF(r.x() + 186.0, r.y() + 6.0, r.width() - 196.0, 17.0),
                          sub, 8.2, rgb(132, 160, 198), families=_FAM,
                          align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
                self._wrapped(p, QRectF(r.x() + 10.0, r.y() + 26.0, r.width() - 20.0, r.height() - 30.0),
                              body, 8.5, rgb(208, 226, 248))

    def _paint_pages(self, p: QPainter) -> None:
        draw_section_title(p, "四个数据页面 · 各自看什么", 22.0, 402.0, 0.0, 0)
        rects = page_rects()
        for i, (title, body) in enumerate(PAGE_GUIDES):
            r = rects[i]
            self._card(p, r, "card")
            draw_text(p, QRectF(r.x() + 10.0, r.y() + 5.0, r.width() - 20.0, 16.0),
                      title, 9.5, rgb(152, 230, 255), bold=True, families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            self._wrapped(p, QRectF(r.x() + 10.0, r.y() + 22.0, r.width() - 20.0, r.height() - 24.0),
                          body, 8.1, rgb(200, 218, 242))

    def _paint_usage(self, p: QPainter) -> None:
        r = _USAGE_RECT
        self._card(p, r, "muted")
        y = r.y() + 9.0
        for title, body in USAGE_NOTES:
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(120, 226, 255, 220))
            p.drawEllipse(QPointF(r.x() + 14.0, y + 7.0), 2.1, 2.1)
            p.restore()
            draw_text(p, QRectF(r.x() + 22.0, y, 70.0, 15.0), title, 8.6, rgb(150, 228, 255),
                      bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
            draw_text(p, QRectF(r.x() + 96.0, y, r.width() - 108.0, 15.0), body, 8.4,
                      rgb(198, 216, 240), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            y += 22.0
        # 免责声明卡片：统一卡片底板 + 警示语义柔光描边，与普通说明区分
        dr = _DISCLAIMER_RECT
        self._card(p, dr, "card", accent="warning", glow=True)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(240, 182, 102, 220))
        p.drawRoundedRect(QRectF(dr.x(), dr.y() + 9.0, 3.0, 14.0), 1.5, 1.5)
        p.restore()
        draw_text(p, QRectF(dr.x() + 12.0, dr.y() + 6.0, 120.0, 17.0),
                  DISCLAIMER_TITLE, 9.6, rgb(252, 206, 138), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(dr.x() + 12.0, dr.y() + 24.0, dr.width() - 24.0, 11.0), "NOTICE", 7.4,
                  rgb(178, 150, 112), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        self._wrapped(p, QRectF(dr.x() + 12.0, dr.y() + 25.0, dr.width() - 24.0, dr.height() - 28.0),
                      DISCLAIMER_TEXT, 8.3, rgb(236, 224, 204))



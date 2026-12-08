# -*- coding: utf-8 -*-
"""桌面音乐软件界面（PySide6 + musicdl）。

布局与配色参照主流音乐软件（Spotify / 网易云桌面版）：
近黑背景 + 灰阶层次 + 品牌绿强调色（60-30-10 原则）。
左侧导航（搜索 / 本地音乐 / 下载管理 / 设置），中部堆叠页面，
底部常驻播放条（封面、控制、进度、音量、循环）。
日志写入 logs/musicdl_gui.log。
"""
import itertools
import json
import logging
import sys
from pathlib import Path

from PySide6.QtCore import (
    QAbstractAnimation, QEasingCurve, QObject, QPropertyAnimation, QRunnable,
    QSize, Qt, QThreadPool, QThread, QTimer, QUrl, Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QFileDialog, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QProgressBar, QPushButton, QSlider, QSpinBox,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget, QMessageBox,
)

from . import core

log = logging.getLogger("musicdl_gui.app")


# ---------------------------------------------------------------- 配色（Spotify 式 60-30-10）
C_BG = "#0f1113"        # 主背景 60%
C_PANEL = "#171a1f"     # 面板/表格 30%
C_CARD = "#1e2229"      # 卡片、输入框
C_LINE = "#262b33"      # 分隔线
C_TEXT = "#e8eaed"      # 主文字
C_SUB = "#9aa3af"       # 次要文字
C_ACCENT = "#1ed760"    # 强调色 10%（品牌绿）
C_ACCENT_DK = "#17b350"

STYLESHEET = f"""
* {{ font-family: "Microsoft YaHei"; font-size: 13px; color: {C_TEXT}; background: transparent; }}
QMainWindow, QDialog {{ background: {C_BG}; }}
QWidget#sidebar {{ background: #0a0c0e; border-right: 1px solid {C_LINE}; }}
QWidget#sidebar QLabel#brand {{ color: {C_TEXT}; font-size: 17px; font-weight: bold; padding: 20px 20px 14px 22px; }}
QWidget#sidebar QLabel#brandSub {{ color: {C_SUB}; font-size: 11px; padding: 0 20px 18px 24px; }}
QListWidget#nav {{ background: transparent; border: none; outline: none; }}
QListWidget#nav::item {{ height: 44px; padding-left: 22px; border-radius: 8px; margin: 3px 12px; color: {C_SUB}; }}
QListWidget#nav::item:selected {{ background: {C_CARD}; color: {C_ACCENT}; border: 1px solid {C_LINE}; }}
QListWidget#nav::item:hover {{ background: #14171c; }}
QWidget#playerbar {{ background: #0a0c0e; border-top: 1px solid {C_LINE}; }}
QPushButton {{ background: {C_CARD}; border: 1px solid {C_LINE}; border-radius: 7px; padding: 7px 14px; color: {C_TEXT}; }}
QPushButton:hover {{ background: #2a2f38; border-color: #3a404c; }}
QPushButton:pressed {{ background: #242933; }}
QPushButton:disabled {{ color: #5a6068; background: #181b20; }}
QPushButton#accentBtn {{ background: {C_ACCENT}; border: none; color: #06130a; font-weight: bold; }}
QPushButton#accentBtn:hover {{ background: {C_ACCENT_DK}; }}
QPushButton#playBtn {{ background: {C_ACCENT}; border: none; border-radius: 24px; min-width: 48px; min-height: 48px; font-size: 18px; color: #06130a; padding: 0; }}
QPushButton#playBtn:hover {{ background: {C_ACCENT_DK}; }}
QPushButton[iconBtn="true"] {{ background: transparent; border: none; font-size: 15px; color: {C_TEXT}; padding: 0; }}
QPushButton[iconBtn="true"]:hover {{ color: {C_ACCENT}; background: #1c2128; border-radius: 8px; }}
QLineEdit, QSpinBox {{ background: {C_CARD}; border: 1px solid {C_LINE}; border-radius: 18px; padding: 8px 10px; selection-background-color: {C_ACCENT_DK}; }}
QSpinBox {{ min-width: 88px; }}
QLineEdit:focus {{ border-color: {C_ACCENT}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 18px; background: transparent; border: none; }}
QSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 16px; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 16px; }}
QSpinBox::up-arrow {{ border-left: 4px solid transparent; border-right: 4px solid transparent; border-bottom: 5px solid {C_SUB}; width: 0; height: 0; }}
QSpinBox::down-arrow {{ border-left: 4px solid transparent; border-right: 4px solid transparent; border-top: 5px solid {C_SUB}; width: 0; height: 0; }}
QSpinBox::up-button:hover QSpinBox::up-arrow {{ border-bottom-color: {C_ACCENT}; }}
QSpinBox::down-button:hover QSpinBox::down-arrow {{ border-top-color: {C_ACCENT}; }}
QSpinBox:disabled::up-arrow, QSpinBox:disabled::down-arrow {{ border-left-color: transparent; border-right-color: transparent; border-top-color: #5a6068; border-bottom-color: #5a6068; }}
QTableWidget {{ background: {C_PANEL}; border: 1px solid {C_LINE}; border-radius: 10px; gridline-color: transparent; }}
QTableWidget::item {{ padding: 6px 10px; border: none; }}
QTableWidget::item:selected {{ background: #2a313c; color: {C_TEXT}; }}
QTableWidget::item:hover {{ background: #20252d; }}
QHeaderView::section {{ background: {C_PANEL}; border: none; border-bottom: 1px solid {C_LINE}; padding: 8px 10px; font-weight: bold; color: {C_SUB}; }}
QProgressBar {{ background: #14171c; border: none; border-radius: 5px; height: 10px; text-align: center; color: {C_SUB}; font-size: 10px; }}
QProgressBar::chunk {{ background: {C_ACCENT}; border-radius: 5px; }}
QSlider::groove:horizontal {{ height: 4px; background: #2c313a; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 12px; margin: -4px 0; background: {C_TEXT}; border-radius: 6px; }}
QSlider::handle:horizontal:hover {{ background: {C_ACCENT}; }}
QSlider::sub-page:horizontal {{ background: {C_ACCENT}; border-radius: 2px; }}
QListWidget#srcList {{ background: {C_PANEL}; border: 1px solid {C_LINE}; border-radius: 10px; padding: 4px; }}
QListWidget#srcList::item {{ padding: 4px 8px; border-radius: 6px; }}
QListWidget#srcList::item:hover {{ background: #20252d; }}
QListWidget#lyrics {{ background: {C_PANEL}; border: 1px solid {C_LINE}; border-radius: 10px; font-size: 14px; }}
QListWidget#lyrics::item {{ padding: 2px 8px; margin: 0 10px; color: {C_SUB}; }}
QListWidget#lyrics::item:selected {{ background: #1c2128; color: {C_ACCENT}; font-weight: bold; border-radius: 6px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; }}
QLabel#nowTitle {{ font-size: 15px; font-weight: bold; color: {C_TEXT}; }}
QLabel#nowArtist {{ font-size: 12px; color: {C_SUB}; }}
QLabel#timeLabel {{ color: {C_SUB}; font-size: 11px; }}
QLabel#statusLabel {{ color: {C_SUB}; }}
QLabel#pageTitle {{ font-size: 20px; font-weight: bold; color: {C_TEXT}; }}
QLabel#pageDesc {{ color: {C_SUB}; }}
QMenu {{ background: {C_CARD}; border: 1px solid {C_LINE}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 24px; border-radius: 6px; }}
QMenu::item:selected {{ background: #2a313c; color: {C_ACCENT}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2c313a; border-radius: 5px; min-height: 40px; }}
QScrollBar::handle:vertical:hover {{ background: #3a404c; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2c313a; border-radius: 5px; min-width: 40px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
"""


def fmt_time(ms):
    if not ms or ms <= 0:
        return "00:00"
    s = int(ms // 1000)
    return f"{s // 60:02d}:{s % 60:02d}"


def rounded_pixmap(size, painter_fn=None):
    """生成带圆角的位图；painter_fn(painter, rect) 用于自定义绘制内容。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, size * 0.14, size * 0.14)
    p.setClipPath(path)
    if painter_fn:
        painter_fn(p, size)
    p.end()
    return pm


def placeholder_cover(size=60):
    def draw(p, s):
        p.fillRect(0, 0, s, s, QColor("#20252d"))
        p.setPen(QColor(C_ACCENT))
        f = QFont("Microsoft YaHei", int(s * 0.42))
        f.setBold(True)
        p.setFont(f)
        p.drawText(0, -int(s * 0.06), s, s, Qt.AlignCenter, "♪")
    return rounded_pixmap(size, draw)


def rounded_image(pixmap, size=60):
    if pixmap.isNull():
        return placeholder_cover(size)
    p = pixmap.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (p.width() - size) // 2)
    y = max(0, (p.height() - size) // 2)
    p = p.copy(x, y, min(size, p.width()), min(size, p.height()))
    if p.width() != size or p.height() != size:
        p = p.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    return rounded_pixmap(size, lambda painter, s: painter.drawPixmap(0, 0, p))


# ---------------------------------------------------------------- 搜索线程
class SearchWorker(QThread):
    """逐源搜索，每个音源返回即发信号，界面增量刷新，慢源不阻塞快源。"""
    source_done = Signal(str, list, str)  # source, items, err
    all_done = Signal(int)                # 成功源数
    failed = Signal(str)

    def __init__(self, keyword, sources, size, parent=None):
        super().__init__(parent)
        self.keyword, self.sources, self.size = keyword, sources, size

    def run(self):
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            ok_src = 0
            with ThreadPoolExecutor(max_workers=min(8, max(1, len(self.sources)))) as ex:
                futs = [ex.submit(core._search_one, s, self.keyword, self.size) for s in self.sources]
                for fut in as_completed(futs):
                    src, items, err = fut.result()
                    if not err:
                        ok_src += 1
                    self.source_done.emit(src, items, err or "")
            self.all_done.emit(ok_src)
        except Exception as e:
            log.exception("搜索线程异常")
            self.failed.emit(f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------- 下载
class DownloadSignals(QObject):
    progress = Signal(int, int, int)   # task_id, done, total
    finished = Signal(int, bool, str)  # task_id, ok, msg


class DownloadWorker(QRunnable):
    def __init__(self, task_id, song, save_dir):
        super().__init__()
        self.task_id, self.song, self.save_dir = task_id, song, save_dir
        self.signals = DownloadSignals()
        self.setAutoDelete(True)

    def run(self):
        try:
            path = core.download(self.song, self.save_dir,
                                 on_progress=lambda d, t: self.signals.progress.emit(self.task_id, d, t))
            self.signals.finished.emit(self.task_id, True, str(path))
        except Exception as e:
            log.error("下载失败 %s - %s: %s: %s", self.song["singers"], self.song["song_name"],
                      type(e).__name__, e)
            self.signals.finished.emit(self.task_id, False, f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------- 音源选择对话框
class SourceSelectDialog(QDialog):
    def __init__(self, catalog, checked, parent=None):
        super().__init__(parent)
        self._catalog = catalog
        self.setWindowTitle("选择音源")
        self.resize(430, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("按名称过滤…")
        lay.addWidget(self.filter_edit)
        self.listw = QListWidget()
        self.listw.setObjectName("srcList")
        lay.addWidget(self.listw, 1)
        row = QHBoxLayout()
        btn_all = QPushButton("全选")
        btn_none = QPushButton("全不选")
        btn_main = QPushButton("恢复默认")
        ok = QPushButton("确定")
        ok.setProperty("class", "accent")
        ok.setStyleSheet(f"QPushButton {{ background: {C_ACCENT}; border: none; color: #06130a; font-weight: bold; }}"
                         f"QPushButton:hover {{ background: {C_ACCENT_DK}; }}")
        ok.setDefault(True)
        for b in (btn_all, btn_none, btn_main):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(ok)
        lay.addLayout(row)

        self._build(set(checked or ()))
        self.filter_edit.textChanged.connect(lambda _: self._build(self._checked_set()))
        btn_all.clicked.connect(lambda: self._set_all(True))
        btn_none.clicked.connect(lambda: self._set_all(False))
        btn_main.clicked.connect(lambda: self._build(set(core.DEFAULT_SOURCES)))
        ok.clicked.connect(self.accept)

    def _build(self, checked):
        cat = None
        self.listw.clear()
        for s in self._catalog:
            if self.filter_edit.text().strip():
                t = self.filter_edit.text().strip().lower()
                if t not in s["name"].lower() and t not in s["musicdl"].lower():
                    continue
            if s["category"] != cat:
                cat = s["category"]
                sep = QListWidgetItem(f"── {cat} ──")
                sep.setFlags(Qt.NoItemFlags)
                sep.setForeground(QColor(C_SUB))
                self.listw.addItem(sep)
            item = QListWidgetItem(s["name"])
            item.setData(Qt.UserRole, s["musicdl"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if s["musicdl"] in checked else Qt.Unchecked)
            self.listw.addItem(item)

    def _checked_set(self):
        return {self.listw.item(i).data(Qt.UserRole) for i in range(self.listw.count())
                if self.listw.item(i).flags() & Qt.ItemIsUserCheckable
                and self.listw.item(i).checkState() == Qt.Checked}

    def _set_all(self, on):
        for i in range(self.listw.count()):
            it = self.listw.item(i)
            if it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def selected(self):
        return [s["musicdl"] for s in self._catalog if s["musicdl"] in self._checked_set()]


# ---------------------------------------------------------------- 搜索页
class SearchPage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self.worker = None
        self.songs = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        lay.setSpacing(10)

        title = QLabel("搜索音乐")
        title.setObjectName("pageTitle")
        lay.addWidget(title)

        top = QHBoxLayout()
        self.keyword = QLineEdit()
        self.keyword.setPlaceholderText("⌕  输入歌名 / 歌手，回车搜索")
        self.keyword.setFixedHeight(38)
        self.keyword.returnPressed.connect(self.do_search)
        self.btn_src = QPushButton("音源")
        self.btn_src.clicked.connect(self.pick_sources)
        self.btn_src.setToolTip("当前启用的音源数量；点此可增减音源")
        self.size_spin = QSpinBox()
        self.size_spin.setRange(1, 30)
        self.size_spin.setSuffix(" 条")
        self.size_spin.setToolTip("每个启用音源最多返回几条结果；总结果 ≈ 音源数 × 每源条数")
        self.size_spin.setValue(int(mw.settings.get("size_per_source", 6)))
        self.btn_search = QPushButton("搜索")
        self.btn_search.setObjectName("accentBtn")
        self.btn_search.setStyleSheet(
            f"QPushButton {{ background: {C_ACCENT}; border: none; color: #06130a; font-weight: bold; padding: 8px 22px; border-radius: 8px; }}"
            f"QPushButton:hover {{ background: {C_ACCENT_DK}; }}")
        self.btn_search.clicked.connect(self.do_search)
        top.addWidget(self.keyword, 1)
        top.addWidget(QLabel("每源条数"))
        top.addWidget(self.size_spin)
        top.addWidget(self.btn_src)
        top.addWidget(self.btn_search)
        lay.addLayout(top)

        self.status = QLabel("双击结果行试听；勾选后可批量下载")
        self.status.setObjectName("statusLabel")
        lay.addWidget(self.status)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["", "歌曲", "歌手", "专辑", "时长", "大小", "音源"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.doubleClicked.connect(self.play_current)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu_results)
        lay.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        b1 = QPushButton("全选")
        b1.clicked.connect(lambda: self.check_all(True))
        b2 = QPushButton("反选")
        b2.clicked.connect(self.invert)
        b3 = QPushButton("下载选中")
        b3.setObjectName("accentBtn")
        b3.setStyleSheet(
            f"QPushButton {{ background: {C_ACCENT}; border: none; color: #06130a; font-weight: bold; padding: 7px 18px; border-radius: 8px; }}"
            f"QPushButton:hover {{ background: {C_ACCENT_DK}; }}")
        b3.clicked.connect(self.download_checked)
        bottom.addWidget(b1)
        bottom.addWidget(b2)
        bottom.addStretch()
        bottom.addWidget(b3)
        lay.addLayout(bottom)
        self.update_src_label()

    def update_src_label(self):
        n = len(self.mw.settings.get("sources", []))
        self.btn_src.setText(f"音源({n})")

    def pick_sources(self):
        dlg = SourceSelectDialog(self.mw.catalog["sources"], self.mw.settings.get("sources", []), self)
        if dlg.exec() == QDialog.Accepted:
            self.mw.settings["sources"] = dlg.selected()
            core.save_settings(self.mw.settings)
            self.update_src_label()

    def do_search(self):
        kw = self.keyword.text().strip()
        if not kw:
            return
        if self.worker and self.worker.isRunning():
            return
        srcs = self.mw.settings.get("sources", [])
        self._src_total = len(srcs)
        self._src_done = 0
        self._ok_rows = 0
        self.failed_srcs = []
        self.songs = []
        self.btn_search.setEnabled(False)
        self.status.setText(f"正在并行搜索「{kw}」，共 {self._src_total} 个音源，结果分源实时返回…")
        self.table.setRowCount(0)
        log.info("界面发起搜索: %s", kw)
        self.worker = SearchWorker(kw, srcs, self.size_spin.value())
        self.worker.source_done.connect(self.on_source_done)
        self.worker.all_done.connect(self.on_all_done)
        self.worker.failed.connect(self.on_fail)
        self.worker.start()

    def on_source_done(self, src, items, err):
        self._src_done += 1
        name = src.replace("MusicClient", "")
        if err:
            self.failed_srcs.append(f"{name}({err.split(':')[0]})")
        if items:
            start = self.table.rowCount()
            self.table.setRowCount(start + len(items))
            for r_off, s in enumerate(items):
                r = start + r_off
                self.songs.append(s)
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                chk.setCheckState(Qt.Checked)
                self.table.setItem(r, 0, chk)
                for c, v in enumerate([s["song_name"], s["singers"], s["album"] or "-",
                                       s["duration"] or "-", s["file_size"] or "-", name], start=1):
                    it = QTableWidgetItem(str(v))
                    it.setData(Qt.UserRole, r)
                    if c == 6:
                        it.setForeground(QColor(C_ACCENT))
                    self.table.setItem(r, c, it)
            self._ok_rows += len(items)
        self.status.setText(f"「{self.keyword.text().strip()}」已返回 {self._src_done}/{self._src_total} 源，"
                            f"累计 {self._ok_rows} 条" +
                            (f"；失败源：{'、'.join(self.failed_srcs)}" if self.failed_srcs else ""))

    def on_all_done(self, ok_src):
        self.btn_search.setEnabled(True)
        self.status.setText(f"搜索完成：{self._src_total} 源中 {ok_src} 个成功，共 {self._ok_rows} 条结果" +
                            (f"；失败源：{'、'.join(self.failed_srcs)}" if self.failed_srcs else ""))

    def on_fail(self, msg):
        self.btn_search.setEnabled(True)
        self.status.setText(f"搜索失败：{msg}")

    def _checked_rows(self):
        rows = []
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it and it.checkState() == Qt.Checked:
                rows.append(r)
        return rows

    def check_all(self, on):
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def invert(self):
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def play_current(self, index):
        r = index.row()
        if not (0 <= r < len(self.songs)):
            return
        rows = self._checked_rows()
        if r in rows:
            queue = [self._as_track(self.songs[i]) for i in rows]
        else:
            queue = [self._as_track(s) for s in self.songs]
        self.mw.play_queue(queue, first=self._as_track(self.songs[r]))

    @staticmethod
    def _as_track(s):
        return {"title": s["song_name"], "singer": s["singers"],
                "source": s["source"].replace("MusicClient", ""), "url": s["download_url"],
                "is_local": False, "cover_url": s.get("cover_url", ""),
                "lyric": s.get("lyric", "")}

    def menu_results(self, pos):
        row = self.table.rowAt(pos.y())
        if row < 0 or row >= len(self.songs):
            return
        s = self.songs[row]
        menu = QMenu(self)
        a1 = menu.addAction(f"试听「{s['song_name']}」")
        a2 = menu.addAction("下载")
        a3 = menu.addAction("复制直链")
        act = menu.exec(self.table.viewport().mapToGlobal(pos))
        if act == a1:
            self.mw.play_queue([self._as_track(s)])
        elif act == a2:
            self.mw.queue_download([s])
        elif act == a3:
            QApplication.clipboard().setText(s["download_url"])

    def download_checked(self):
        rows = self._checked_rows()
        if not rows:
            self.status.setText("没有勾选任何条目")
            return
        self.mw.queue_download([self.songs[r] for r in rows])


# ---------------------------------------------------------------- 本地音乐页
class LibraryPage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self.items = []
        self._rows = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        lay.setSpacing(10)

        title = QLabel("本地音乐")
        title.setObjectName("pageTitle")
        lay.addWidget(title)

        top = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("⌕  过滤本地曲目…")
        self.filter.textChanged.connect(self.fill)
        b_refresh = QPushButton("刷新")
        b_refresh.clicked.connect(self.refresh)
        b_open = QPushButton("打开目录")
        b_open.clicked.connect(self.open_dir)
        top.addWidget(self.filter, 1)
        top.addWidget(b_refresh)
        top.addWidget(b_open)
        lay.addLayout(top)

        self.info = QLabel("")
        self.info.setObjectName("statusLabel")
        lay.addWidget(self.info)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["歌曲", "歌手", "大小", "格式", "路径"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.doubleClicked.connect(self.play_current)
        lay.addWidget(self.table, 1)
        self.refresh()

    def refresh(self):
        self.items = core.scan_library(self.mw.settings["download_dir"])
        self.fill()
        self.info.setText(f"共 {len(self.items)} 首，目录：{self.mw.settings['download_dir']}")

    def fill(self):
        kw = self.filter.text().strip().lower()
        rows = [it for it in self.items if not kw or kw in (it["title"] + it["singer"]).lower()]
        self.table.setRowCount(len(rows))
        for r, it in enumerate(rows):
            vals = [it["title"], it["singer"] or "-", it["size"], Path(it["path"]).suffix.lstrip("."), it["path"]]
            for c, v in enumerate(vals):
                t = QTableWidgetItem(str(v))
                t.setData(Qt.UserRole, it["path"])
                self.table.setItem(r, c, t)
        self._rows = rows

    def play_current(self, index):
        r = index.row()
        if not (0 <= r < len(self._rows)):
            return
        queue = [self._track(it) for it in self._rows]
        self.mw.play_queue(queue, first=self._track(self._rows[r]))

    @staticmethod
    def _track(it):
        return {"title": it["title"], "singer": it["singer"] or "本地音乐",
                "source": "本地", "url": it["path"], "is_local": True, "cover_url": "",
                "lyric": core.find_local_lrc(it["path"])}

    def open_dir(self):
        d = self.mw.settings["download_dir"]
        if sys.platform == "win32":
            import os
            os.startfile(d)  # noqa: S606


# ---------------------------------------------------------------- 下载管理页
class DownloadPage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self.tasks = {}
        self._ids = itertools.count(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        lay.setSpacing(10)

        title = QLabel("下载管理")
        title.setObjectName("pageTitle")
        lay.addWidget(title)
        tip = QLabel("并发 3 个任务；歌词需在歌词页手动保存")
        tip.setObjectName("statusLabel")
        lay.addWidget(tip)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["文件", "音源", "大小", "状态", "进度"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.verticalHeader().setDefaultSectionSize(40)
        lay.addWidget(self.table, 1)

    def queue(self, songs):
        pool = QThreadPool.globalInstance()
        pool.setMaxThreadCount(3)
        for s in songs:
            tid = next(self._ids)
            r = self.table.rowCount()
            self.table.insertRow(r)
            name = f"{s['singers']} - {s['song_name']}.{s['ext']}"
            self.tasks[tid] = {"row": r, "song": s}
            self.table.setItem(r, 0, QTableWidgetItem(name))
            self.table.setItem(r, 1, QTableWidgetItem(s["source"].replace("MusicClient", "")))
            self.table.setItem(r, 2, QTableWidgetItem(s["file_size"] or "-"))
            self.table.setItem(r, 3, QTableWidgetItem("排队中"))
            bar = QProgressBar()
            bar.setRange(0, 100)
            self.table.setCellWidget(r, 4, bar)
            w = DownloadWorker(tid, s, self.mw.settings["download_dir"])
            w.signals.progress.connect(self.on_progress)
            w.signals.finished.connect(self.on_finished)
            pool.start(w)
        log.info("加入下载队列 %d 个任务", len(songs))

    def on_progress(self, tid, done, total):
        t = self.tasks.get(tid)
        if not t:
            return
        bar = self.table.cellWidget(t["row"], 4)
        if total:
            bar.setRange(0, 100)
            bar.setValue(int(done * 100 / total))
        else:
            bar.setRange(0, 0)  # 忙碌指示

    def on_finished(self, tid, ok, msg):
        t = self.tasks.get(tid)
        if not t:
            return
        row = t["row"]
        if ok:
            self.table.item(row, 3).setText("完成")
            bar = self.table.cellWidget(row, 4)
            bar.setRange(0, 100)
            bar.setValue(100)
        else:
            self.table.item(row, 3).setText(f"失败：{msg[:80]}")
        self.tasks.pop(tid, None)
        self.mw.library.refresh()


# ---------------------------------------------------------------- 歌词
class LyricWorker(QThread):
    done = Signal(list, dict)

    def __init__(self, keyword, sources, size, parent=None):
        super().__init__(parent)
        self.keyword, self.sources, self.size = keyword, sources, size

    def run(self):
        try:
            # 先走各源公开歌词接口直取（秒级），失败再回退 musicdl 全量搜索
            fast = core.fetch_lyric_fast(self.keyword)
            if fast:
                self.done.emit([fast], {})
                return
            songs, failed = core.search_lyrics(self.keyword, self.sources, self.size)
            self.done.emit(songs, failed)
        except Exception as e:
            log.exception("歌词搜索线程异常")
            self.done.emit([], {"__all__": f"{type(e).__name__}: {e}"})


class LyricsPage(QWidget):
    """歌词页：当前播放歌词同步滚动 + 按关键词搜索歌词 + 保存到下载目录。"""

    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self.worker = None
        self._synced = False
        self._entries = []      # [(ms, line)] 或 [(0, line)]
        self._line_idx = -1
        self._raw_text = ""
        self._meta = ("", "")   # 当前显示歌词对应的 (singer, title)
        self._results = []      # 歌词搜索结果
        self._track = {}        # 当前播放曲目信息（保存歌词时定位同目录）

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        lay.setSpacing(10)

        title = QLabel("歌词")
        title.setObjectName("pageTitle")
        lay.addWidget(title)

        self.lbl_now = QLabel("未在播放")
        self.lbl_now.setObjectName("nowArtist")
        lay.addWidget(self.lbl_now)

        top = QHBoxLayout()
        self.keyword = QLineEdit()
        self.keyword.setPlaceholderText("⌕  搜索歌词：输入歌名 / 歌手，回车搜索")
        self.keyword.setFixedHeight(36)
        self.keyword.returnPressed.connect(self.do_search)
        self.btn_search = QPushButton("搜索歌词")
        self.btn_search.setStyleSheet(
            f"QPushButton {{ background: {C_ACCENT}; border: none; color: #06130a; font-weight: bold; padding: 7px 18px; border-radius: 8px; }}"
            f"QPushButton:hover {{ background: {C_ACCENT_DK}; }}")
        self.btn_search.clicked.connect(self.do_search)
        self.btn_cur = QPushButton("为当前播放搜歌词")
        self.btn_cur.clicked.connect(self.search_for_current)
        top.addWidget(self.keyword, 1)
        top.addWidget(self.btn_cur)
        top.addWidget(self.btn_search)
        lay.addLayout(top)

        self.status = QLabel("支持 LRC 逐行同步：播放中自动高亮当前行")
        self.status.setObjectName("statusLabel")
        lay.addWidget(self.status)

        self.results = QTableWidget(0, 3)
        self.results.setHorizontalHeaderLabels(["歌曲", "歌手", "音源"])
        self.results.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.results.verticalHeader().setVisible(False)
        self.results.setShowGrid(False)
        self.results.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.results.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.results.verticalHeader().setDefaultSectionSize(36)
        self.results.setMaximumHeight(150)
        self.results.clicked.connect(self.on_result_pick)
        self.results.setVisible(False)
        lay.addWidget(self.results)

        self.listw = QListWidget()
        self.listw.setObjectName("lyrics")
        self.listw.setSelectionMode(QAbstractItemView.NoSelection)
        self.listw.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.listw.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.listw.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.listw, 1)
        self._anim = None
        self._pad_rows = 5  # 歌词首尾留白行数，保证首尾句也能居中

        bottom = QHBoxLayout()
        self.btn_save = QPushButton("保存歌词到下载目录")
        self.btn_save.clicked.connect(self.save_current)
        self.btn_copy = QPushButton("复制歌词")
        self.btn_copy.clicked.connect(self.copy_current)
        bottom.addStretch()
        bottom.addWidget(self.btn_copy)
        bottom.addWidget(self.btn_save)
        lay.addLayout(bottom)

    # ---- 显示
    def set_track(self, track):
        """跟随当前播放：加载本地同名歌词或在线歌曲自带歌词，仅显示不落盘。"""
        self._track = dict(track)
        self._meta = (track.get("singer", ""), track.get("title", ""))
        self.lbl_now.setText(f"当前播放：{track['singer']} - {track['title']}")
        text = (track.get("lyric") or "").strip()
        if not text and track.get("is_local") and track.get("url"):
            text = core.find_local_lrc(track["url"])
        if text:
            self._show(text)
            self.status.setText("已加载歌词；需要保存请点下方「保存歌词到下载目录」")
        else:
            self._show("")
            self.status.setText("暂无歌词，可点上方「为当前播放搜歌词」手动查找")

    def _show(self, text):
        self._raw_text = text
        self.listw.clear()
        self._line_idx = -1
        if not text:
            self._synced = False
            self._entries = []
            self.listw.addItem(QListWidgetItem("（暂无歌词）"))
            return
        self._synced, self._entries = core.parse_lrc(text)
        # 行高固定 40px（显式 sizeHint），滚动目标可精确计算不抖动；
        # 留白行数按视口一半高度确定，保证第一句/最后一句也能滚到视口正中
        row_h = 40
        vp_h = max(self.listw.viewport().height() or 400, 500)
        self._pad_rows = max(8, int(vp_h // 2 // row_h) + 1)

        def blank_item():
            b = QListWidgetItem(" ")
            b.setFlags(Qt.NoItemFlags)
            b.setSizeHint(QSize(10, row_h))
            return b

        for _ in range(self._pad_rows):
            self.listw.addItem(blank_item())
        for _, line in self._entries:
            it = QListWidgetItem(line)
            it.setTextAlignment(Qt.AlignCenter)
            it.setSizeHint(QSize(10, row_h))
            self.listw.addItem(it)
        for _ in range(self._pad_rows):
            self.listw.addItem(blank_item())
        self.status.setText("已加载 LRC 歌词，播放时逐行高亮并居中跟随" if self._synced
                            else f"纯文本歌词，共 {len(self._entries)} 行（无时间轴，不随播放滚动）")

    def sync_position(self, ms):
        """由主窗口 positionChanged 驱动：二分查找当前行，逐行样式切换 + 平滑滚动居中。"""
        if not self._synced or not self._entries:
            return
        lo, hi, idx = 0, len(self._entries) - 1, -1
        while lo <= hi:
            mid = (lo + hi) // 2
            if self._entries[mid][0] <= ms:
                idx = mid
                lo = mid + 1
            else:
                hi = mid - 1
        if idx < 0 or idx + self._pad_rows == self._line_idx:
            return
        row = idx + self._pad_rows
        # 上一行恢复正常样式
        if 0 <= self._line_idx < self.listw.count() and self.listw.item(self._line_idx).flags() & Qt.ItemIsEnabled:
            prev = self.listw.item(self._line_idx)
            prev.setForeground(QColor(C_SUB))
            f = prev.font()
            f.setBold(False)
            f.setPointSize(13)
            prev.setFont(f)
        self._line_idx = row
        # 当前行：强调色 + 加粗放大，形成卡拉OK式动态效果
        cur = self.listw.item(row)
        cur.setForeground(QColor(C_ACCENT))
        f = cur.font()
        f.setBold(True)
        f.setPointSize(16)
        cur.setFont(f)
        # 等字号变化引发的重排完成后再计算居中位置，避免滚偏
        QTimer.singleShot(0, lambda r=row, a=self.isVisible(): self._safe_scroll(r, a))

    def _safe_scroll(self, row, animate):
        """滚动失败只记日志，不中断歌词同步。"""
        try:
            self._scroll_to(row, animate)
        except Exception as e:
            log.warning("歌词滚动失败: %s", e)

    def _scroll_to(self, row, animate=True):
        bar = self.listw.verticalScrollBar()
        item = self.listw.item(row)
        if item is None:
            return
        vp_h = max(self.listw.viewport().height(), 1)
        target = self.listw.visualItemRect(item).center().y() + bar.value() - vp_h // 2
        target = max(0, min(int(target), bar.maximum()))
        if not animate or abs(bar.value() - target) < 4:
            bar.setValue(target)
            return
        try:
            if self._anim is not None and self._anim.state() == QAbstractAnimation.State.Running:
                self._anim.stop()
        except RuntimeError:
            pass  # 上一个动画对象已被 Qt 回收，直接换新的
        self._anim = QPropertyAnimation(bar, b"value", self)
        self._anim.setDuration(260)
        self._anim.setStartValue(bar.value())
        self._anim.setEndValue(target)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.start()

    def showEvent(self, event):
        super().showEvent(event)
        # 切回歌词页时立即对准当前行
        if self._synced and 0 <= self._line_idx < self.listw.count():
            QTimer.singleShot(0, lambda: self._scroll_to(self._line_idx, animate=False))

    # ---- 歌词搜索
    def do_search(self, kw=None):
        kw = (kw if kw is not None else self.keyword.text()).strip()
        if not kw:
            return
        if self.worker and self.worker.isRunning():
            return
        self.btn_search.setEnabled(False)
        self.status.setText(f"正在搜索歌词「{kw}」…")
        log.info("歌词搜索: %s", kw)
        self.worker = LyricWorker(kw, self.mw.settings.get("sources", []), self.mw.settings.get("size_per_source", 6))
        self.worker.done.connect(self.on_search_done)
        self.worker.start()

    def search_for_current(self):
        if not self._meta[1]:
            self.status.setText("当前没有播放中的曲目")
            return
        self.keyword.setText(f"{self._meta[1]} {self._meta[0]}".strip())
        self.do_search()

    def on_search_done(self, songs, failed):
        self.btn_search.setEnabled(True)
        # 只保留带歌词的结果，歌词搜索才有意义
        with_lrc = [s for s in songs if (s.get("lyric") or "").strip()]
        self._results = with_lrc
        self.results.setVisible(True)
        self.results.setRowCount(len(with_lrc))
        for r, s in enumerate(with_lrc):
            for c, v in enumerate([s["song_name"], s["singers"], s["source"].replace("MusicClient", "")]):
                it = QTableWidgetItem(str(v))
                it.setData(Qt.UserRole, r)
                self.results.setItem(r, c, it)
        if failed:
            log.info("歌词搜索部分音源失败: %s", {k: v for k, v in failed.items()})
        self.status.setText(f"找到 {len(with_lrc)} 条带歌词的结果（共 {len(songs)} 条），点选一行查看" +
                            ("；部分音源失败" if failed else ""))

    def on_result_pick(self, index):
        r = index.row()
        if not (0 <= r < len(self._results)):
            return
        s = self._results[r]
        self._meta = (s["singers"], s["song_name"])
        self.lbl_now.setText(f"已选歌词：{s['singers']} - {s['song_name']}（{s['source'].replace('MusicClient','')}）")
        self._show(s["lyric"])

    # ---- 保存 / 复制
    def save_current(self):
        if not self._raw_text.strip():
            self.status.setText("没有可保存的歌词")
            return
        # 本地曲目歌词存音频所在目录；在线曲目存下载目录
        if self._track.get("is_local") and self._track.get("url"):
            save_dir = Path(self._track["url"]).parent
        else:
            save_dir = self.mw.settings["download_dir"]
        try:
            path = core.save_lyric(self._raw_text, self._meta[0], self._meta[1], str(save_dir))
            self.status.setText(f"歌词已保存：{path}")
        except Exception as e:
            self.status.setText(f"保存失败：{e}")
            log.error("歌词保存失败: %s", e)

    def copy_current(self):
        if self._raw_text.strip():
            QApplication.clipboard().setText(self._raw_text)
            self.status.setText("歌词已复制到剪贴板")


# ---------------------------------------------------------------- 设置页
class SettingsPage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        lay.setSpacing(10)

        title = QLabel("设置")
        title.setObjectName("pageTitle")
        lay.addWidget(title)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("下载目录："))
        self.dir_edit = QLineEdit(mw.settings["download_dir"])
        self.dir_edit.setStyleSheet("border-radius: 8px;")
        b_browse = QPushButton("浏览…")
        b_browse.clicked.connect(self.browse)
        row1.addWidget(self.dir_edit, 1)
        row1.addWidget(b_browse)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("每音源返回条数："))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(1, 30)
        self.size_spin.setValue(int(mw.settings.get("size_per_source", 6)))
        row2.addWidget(self.size_spin)
        row2.addStretch()
        lay.addLayout(row2)

        row_import = QHBoxLayout()
        self.btn_import = QPushButton("导入音源清单…")
        self.btn_import.setToolTip("选择外部音源 JSON 清单（格式同内置清单），合并到当前目录")
        self.btn_import.clicked.connect(self.import_sources)
        row_import.addWidget(self.btn_import)
        row_import.addStretch()
        lay.addLayout(row_import)

        lay.addWidget(QLabel("启用音源（打勾后保存）："))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("⌕  过滤…")
        self.filter.textChanged.connect(self.fill)
        self.listw = QListWidget()
        self.listw.setObjectName("srcList")
        lay.addWidget(self.filter)
        lay.addWidget(self.listw, 1)
        self.fill()

        b_save = QPushButton("保存设置")
        b_save.setObjectName("accentBtn")
        b_save.setStyleSheet(
            f"QPushButton {{ background: {C_ACCENT}; border: none; color: #06130a; font-weight: bold; padding: 8px 22px; border-radius: 8px; }}"
            f"QPushButton:hover {{ background: {C_ACCENT_DK}; }}")
        b_save.clicked.connect(self.save)
        lay.addWidget(b_save, 0, Qt.AlignLeft)

    def fill(self):
        kw = self.filter.text().strip().lower()
        checked = set(self.mw.settings.get("sources", []))
        self.listw.clear()
        cat = None
        for s in self.mw.catalog["sources"]:
            if kw and kw not in s["name"].lower() and kw not in s["musicdl"].lower():
                continue
            if s["category"] != cat:
                cat = s["category"]
                sep = QListWidgetItem(f"── {s['category']} ──")
                sep.setFlags(Qt.NoItemFlags)
                sep.setForeground(QColor(C_SUB))
                self.listw.addItem(sep)
            tag = " · 自定义" if s.get("custom") else ""
            item = QListWidgetItem(f"{s['name']}  ({s['musicdl'].replace('MusicClient','')}){tag}")
            item.setData(Qt.UserRole, s["musicdl"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if s["musicdl"] in checked else Qt.Unchecked)
            self.listw.addItem(item)

    def import_sources(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择音源清单", "", "JSON 清单 (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as e:
            QMessageBox.warning(self, "导入失败", f"清单解析失败：{e}")
            return
        items, skipped = core.import_sources_from_data(data)
        if not items:
            QMessageBox.warning(self, "导入失败", "清单里没有可识别的音源条目")
            return
        self.mw.catalog["sources"] = core.add_custom_sources(items)
        self.mw._brand_sub.setText(f"音乐台 · {len(self.mw.catalog['sources'])} 源聚合")
        self.fill()
        msg = f"已导入 {len(items)} 个音源"
        if skipped:
            msg += f"，跳过 {len(skipped)} 条无效记录"
        QMessageBox.information(self, "导入完成", msg)

    def browse(self):
        d = QFileDialog.getExistingDirectory(self, "选择下载目录", self.dir_edit.text())
        if d:
            self.dir_edit.setText(d)

    def save(self):
        sel = [self.listw.item(i).data(Qt.UserRole) for i in range(self.listw.count())
               if self.listw.item(i).flags() & Qt.ItemIsUserCheckable
               and self.listw.item(i).checkState() == Qt.Checked]
        if not sel:
            QMessageBox.warning(self, "提示", "至少保留一个音源")
            return
        self.mw.settings["sources"] = sel
        self.mw.settings["download_dir"] = self.dir_edit.text().strip()
        self.mw.settings["size_per_source"] = self.size_spin.value()
        self.mw.settings["custom_sources"] = [s for s in self.mw.catalog["sources"] if s.get("custom")]
        core.save_settings(self.mw.settings)
        Path(self.mw.settings["download_dir"]).mkdir(parents=True, exist_ok=True)
        self.mw.search_page.update_src_label()
        self.mw.library.refresh()
        QMessageBox.information(self, "已保存", "设置已生效")


# ---------------------------------------------------------------- 主窗口
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MusicDL 音乐台")
        self.resize(1180, 780)
        self.settings = core.load_settings()
        self.catalog = core.load_source_catalog()
        self.playlist = []
        self._playing_item = None
        self._seeking = False
        self.loop_single = self.settings.get("loop_mode") == "single"

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.audio.setVolume(float(self.settings.get("volume", 80)) / 100.0)
        self.player.positionChanged.connect(self.on_position)
        self.player.durationChanged.connect(self.on_duration)
        self.player.mediaStatusChanged.connect(self.on_media_status)
        self.player.errorOccurred.connect(self.on_player_error)

        self.net = QNetworkAccessManager(self)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(200)
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(0, 0, 0, 0)
        s_lay.setSpacing(0)
        brand = QLabel("MusicDL")
        brand.setObjectName("brand")
        brand_sub = QLabel(f"音乐台 · {len(self.catalog['sources'])} 源聚合")
        brand_sub.setObjectName("brandSub")
        self._brand_sub = brand_sub
        s_lay.addWidget(brand)
        s_lay.addWidget(brand_sub)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        for name in ("⌕   搜索音乐", "≡   歌词", "♫   本地音乐", "⤓   下载管理", "⚙   设置"):
            self.nav.addItem(name)
        s_lay.addWidget(self.nav, 1)

        self.stack = QStackedWidget()
        self.search_page = SearchPage(self)
        self.lyrics_page = LyricsPage(self)
        self.library = LibraryPage(self)
        self.download_page = DownloadPage(self)
        self.settings_page = SettingsPage(self)
        for p in (self.search_page, self.lyrics_page, self.library, self.download_page, self.settings_page):
            self.stack.addWidget(p)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        body.addWidget(sidebar)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)
        root.addWidget(self._build_playerbar())
        self.setCentralWidget(central)
        log.info("主窗口初始化完成，音源 %d 个，下载目录 %s",
                 len(self.settings.get("sources", [])), self.settings["download_dir"])

    # ---------------- 播放条
    def _build_playerbar(self):
        bar = QWidget()
        bar.setObjectName("playerbar")
        bar.setFixedHeight(92)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(18, 10, 18, 10)
        lay.setSpacing(16)

        # 封面
        self.lbl_cover = QLabel()
        self.lbl_cover.setFixedSize(60, 60)
        self.lbl_cover.setPixmap(placeholder_cover(60))
        lay.addWidget(self.lbl_cover)

        left = QVBoxLayout()
        left.setSpacing(2)
        self.lbl_title = QLabel("未在播放")
        self.lbl_title.setObjectName("nowTitle")
        self.lbl_artist = QLabel("双击搜索结果或本地曲目开始播放")
        self.lbl_artist.setObjectName("nowArtist")
        left.addWidget(self.lbl_title)
        left.addWidget(self.lbl_artist)

        center = QVBoxLayout()
        center.setSpacing(4)
        btns = QHBoxLayout()
        btns.addStretch()
        self.btn_mode = QPushButton("列表循环")
        self.btn_mode.setFixedHeight(30)
        self.btn_mode.clicked.connect(self.switch_loop)
        self.btn_prev = QPushButton("◀◀")
        self.btn_prev.setFixedSize(36, 36)
        self.btn_prev.setProperty("iconBtn", True)
        self.btn_play = QPushButton("▶")
        self.btn_play.setObjectName("playBtn")
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_next = QPushButton("▶▶")
        self.btn_next.setProperty("iconBtn", True)
        self.btn_next.setFixedSize(36, 36)
        self.btn_prev.clicked.connect(self.play_prev)
        self.btn_next.clicked.connect(self.play_next)
        btns.addWidget(self.btn_mode)
        btns.addWidget(self.btn_prev)
        btns.addWidget(self.btn_play)
        btns.addWidget(self.btn_next)
        btns.addStretch()
        seek = QHBoxLayout()
        seek.setSpacing(8)
        self.lbl_pos = QLabel("00:00")
        self.lbl_pos.setObjectName("timeLabel")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._do_seek)
        self.lbl_dur = QLabel("00:00")
        self.lbl_dur.setObjectName("timeLabel")
        seek.addWidget(self.lbl_pos)
        seek.addWidget(self.slider, 1)
        seek.addWidget(self.lbl_dur)
        center.addLayout(btns)
        center.addLayout(seek)

        right = QVBoxLayout()
        vol_row = QHBoxLayout()
        vol_row.addStretch()
        vol_row.addWidget(QLabel("音量"))
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(self.settings.get("volume", 80)))
        self.vol.setFixedWidth(110)
        self.vol.valueChanged.connect(self._on_volume)
        vol_row.addWidget(self.vol)
        right.addLayout(vol_row)
        right.addStretch()

        lay.addLayout(left, 4)
        lay.addLayout(center, 6)
        lay.addLayout(right, 2)
        return bar

    def _on_volume(self, v):
        self.audio.setVolume(v / 100.0)
        if v % 10 == 0:  # 拖动中减少写盘频率
            self.settings["volume"] = v
            core.save_settings(self.settings)

    # ---------------- 封面
    def _fetch_cover(self, url):
        if not url:
            self.lbl_cover.setPixmap(placeholder_cover(60))
            return
        try:
            req = QNetworkRequest(QUrl(url))
            reply = self.net.get(req)
            reply.finished.connect(lambda: self._on_cover(reply))
        except Exception as e:
            log.debug("封面请求失败: %s", e)
            self.lbl_cover.setPixmap(placeholder_cover(60))

    def _on_cover(self, reply):
        try:
            if reply.error():
                return
            data = bytes(reply.readAll())
            if not data:
                return
            pm = QPixmap()
            if pm.loadFromData(data):
                self.lbl_cover.setPixmap(rounded_image(pm, 60))
        except Exception as e:
            log.debug("封面解析失败: %s", e)
        finally:
            reply.deleteLater()

    # ---------------- 播放控制
    def play_queue(self, queue, first=None):
        if not queue:
            return
        self.playlist = queue
        target = first or queue[0]
        self._play(target)

    def _play(self, track):
        self._playing_item = track
        url = track["url"]
        if track.get("is_local"):
            self.player.setSource(QUrl.fromLocalFile(url))
        else:
            self.player.setSource(QUrl(url))
        self.player.play()
        self.lbl_title.setText(track["title"])
        self.lbl_artist.setText(f"{track['singer']}  ·  {track['source']}")
        self.btn_play.setText("❚❚")
        self._fetch_cover(track.get("cover_url", ""))
        self.lyrics_page.set_track(track)
        log.info("播放: %s - %s [%s]", track["singer"], track["title"], track["url"][:120])

    def toggle_play(self):
        if not self._playing_item:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.btn_play.setText("▶")
        else:
            self.player.play()
            self.btn_play.setText("❚❚")

    def _current_index(self):
        if not self._playing_item:
            return -1
        for i, t in enumerate(self.playlist):
            if t["url"] == self._playing_item["url"]:
                return i
        return 0

    def play_next(self):
        if not self.playlist:
            return
        idx = self._current_index() + 1
        if idx >= len(self.playlist):
            idx = 0
        self._play(self.playlist[idx])

    def play_prev(self):
        if not self.playlist:
            return
        idx = self._current_index() - 1
        if idx < 0:
            idx = len(self.playlist) - 1
        self._play(self.playlist[idx])

    def switch_loop(self):
        self.loop_single = not self.loop_single
        self.settings["loop_mode"] = "single" if self.loop_single else "list"
        core.save_settings(self.settings)
        self.btn_mode.setText("单曲循环" if self.loop_single else "列表循环")
        log.info("循环模式切换为 %s", self.settings["loop_mode"])

    def on_media_status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.loop_single:
                self.player.setPosition(0)
                self.player.play()
            else:
                self.play_next()

    def on_player_error(self, err, msg):
        self.lbl_artist.setText(f"播放失败：{msg or err}")
        log.error("播放失败: %s (%s) url=%s", msg, err,
                  (self._playing_item or {}).get("url", "")[:120])

    def on_position(self, pos):
        if not self._seeking:
            self.slider.setValue(pos)
        self.lbl_pos.setText(fmt_time(pos))
        self.lyrics_page.sync_position(pos)

    def on_duration(self, dur):
        self.slider.setRange(0, int(dur))
        self.lbl_dur.setText(fmt_time(dur))

    def _do_seek(self):
        self._seeking = False
        self.player.setPosition(self.slider.value())

    # ---------------- 下载入口
    def queue_download(self, songs):
        self.download_page.queue(songs)
        self.nav.setCurrentRow(3)


def main():
    app_log = core.setup_logging()
    # pythonw 启动时 stdout/stderr 为 None，musicdl 内部 print 会崩溃，统一重定向到日志
    if sys.stdout is None:
        sys.stdout = sys.stderr = core.StdoutTee()
    sys.excepthook = lambda t, v, tb: app_log.error("未捕获异常 %s: %s", t.__name__, v, exc_info=(t, v, tb))
    log.info("=== MusicDL 音乐台启动 ===")

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    win = MainWindow()
    win.show()
    code = app.exec()
    log.info("=== MusicDL 音乐台退出 (code=%s) ===", code)
    sys.exit(code)


if __name__ == "__main__":
    main()

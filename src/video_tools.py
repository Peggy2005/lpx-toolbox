"""Video / GIF conversion — MOV ↔ MP4 ↔ GIF using bundled ffmpeg."""
import os
import re
import subprocess
from pathlib import Path
from typing import List, Optional

import imageio_ffmpeg

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QProgressBar, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

OUTPUT_DIR = "/Users/lin/Desktop/lpx-agent/output"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

VIDEO_EXTS = {".mov", ".mp4", ".m4v", ".mp4"}
GIF_EXTS   = {".gif"}
ALL_EXTS   = VIDEO_EXTS | GIF_EXTS | {".m4p"}

# CRF: lower = better quality, larger file
CRF_MAP = {"高畫質": 18, "標準": 23, "小體積": 28}


def _parse_duration(line: str) -> Optional[float]:
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", line)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return None


def _parse_time(line: str) -> Optional[float]:
    m = re.search(r"time=(\d+):(\d+):(\d+\.?\d*)", line)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return None


def _run_ffmpeg(cmd: List[str], progress_cb=None) -> str:
    """Run ffmpeg, call progress_cb(0-100), return stderr on failure."""
    proc = subprocess.Popen(
        cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL,
        text=True, bufsize=1,
    )
    duration: Optional[float] = None
    stderr_buf: List[str] = []
    for line in proc.stderr:
        stderr_buf.append(line)
        if duration is None:
            duration = _parse_duration(line)
        if progress_cb and duration:
            t = _parse_time(line)
            if t is not None:
                progress_cb(min(99, int(t / duration * 100)))
    proc.wait()
    if proc.returncode != 0:
        return "".join(stderr_buf[-20:])
    if progress_cb:
        progress_cb(100)
    return ""


def build_cmd(src: str, dst: str, out_fmt: str,
              gif_fps: int, gif_width: int, crf: int) -> List[List[str]]:
    """Return list of ffmpeg command(s) for the conversion."""
    ext_in = Path(src).suffix.lower()

    if out_fmt == "gif":
        scale = f"scale={gif_width}:-2:flags=lanczos" if gif_width > 0 \
                else "scale=iw:-2:flags=lanczos"
        vf = (f"fps={gif_fps},{scale},"
              "split[s0][s1];[s0]palettegen=max_colors=256[p];[s1][p]paletteuse=dither=bayer")
        return [[FFMPEG, "-y", "-i", src, "-vf", vf, "-loop", "0", dst]]

    if ext_in == ".gif":
        # GIF → video: ensure even dimensions for yuv420p
        return [[FFMPEG, "-y", "-i", src,
                 "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                 "-pix_fmt", "yuv420p",
                 "-movflags", "faststart", dst]]

    # video → video
    extra = ["-movflags", "faststart"] if out_fmt == "mp4" else []
    return [[FFMPEG, "-y", "-i", src,
             "-c:v", "libx264", "-crf", str(crf),
             "-c:a", "aac", "-b:a", "128k",
             *extra, dst]]


# ── worker ────────────────────────────────────────────────────────────────────

class ConvertWorker(QThread):
    file_progress = pyqtSignal(int, int)    # row, 0-100
    file_done     = pyqtSignal(int, str)    # row, err (empty = OK)
    all_done      = pyqtSignal()

    def __init__(self, files: List[str], out_dir: str, out_fmt: str,
                 gif_fps: int, gif_width: int, crf: int):
        super().__init__()
        self.files     = files
        self.out_dir   = out_dir
        self.out_fmt   = out_fmt
        self.gif_fps   = gif_fps
        self.gif_width = gif_width
        self.crf       = crf

    def run(self) -> None:
        os.makedirs(self.out_dir, exist_ok=True)
        for i, src in enumerate(self.files):
            dst = os.path.join(
                self.out_dir,
                Path(src).stem + "_converted." + self.out_fmt,
            )
            cmds = build_cmd(src, dst, self.out_fmt,
                             self.gif_fps, self.gif_width, self.crf)
            err = ""
            for cmd in cmds:
                err = _run_ffmpeg(cmd, lambda p, i=i: self.file_progress.emit(i, p))
                if err:
                    break
            self.file_done.emit(i, err)
        self.all_done.emit()


# ── drop table ────────────────────────────────────────────────────────────────

class VideoDropTable(QTableWidget):
    def __init__(self):
        super().__init__(0, 4)
        self.setHorizontalHeaderLabels(["檔案名稱", "格式", "大小", "狀態"])
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            self.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAcceptDrops(True)
        self._paths: List[str] = []

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            self.add_file(url.toLocalFile())
        e.acceptProposedAction()

    def add_file(self, path: str) -> None:
        ext = Path(path).suffix.lower()
        if ext not in ALL_EXTS or path in self._paths:
            return
        self._paths.append(path)
        row = self.rowCount()
        self.insertRow(row)
        size = os.path.getsize(path)
        sz = f"{size/1024**2:.1f} MB" if size >= 1024**2 else f"{size/1024:.0f} KB"
        self.setItem(row, 0, QTableWidgetItem(Path(path).name))
        self.setItem(row, 1, QTableWidgetItem(ext.upper().lstrip(".")))
        self.setItem(row, 2, QTableWidgetItem(sz))
        self.setItem(row, 3, QTableWidgetItem("等待中"))

    def set_status(self, row: int, text: str, color: str) -> None:
        item = QTableWidgetItem(text)
        item.setForeground(QBrush(QColor(color)))
        self.setItem(row, 3, item)

    def remove_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.selectedIndexes()}, reverse=True)
        for row in rows:
            self.removeRow(row)
            self._paths.pop(row)

    def clear_all(self) -> None:
        self.setRowCount(0)
        self._paths.clear()


# ── main widget ───────────────────────────────────────────────────────────────

class VideoConvertWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._worker: Optional[ConvertWorker] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        title = QLabel("影片 / GIF 轉換（MOV ↔ MP4 ↔ GIF）")
        title.setObjectName("sectionTitle")
        root.addWidget(title)

        hint = QLabel("將影片或 GIF 拖入下方，選擇輸出格式後開始轉換。")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.table = VideoDropTable()
        root.addWidget(self.table, stretch=1)

        # ── options ──
        opt_box = QGroupBox("轉換設定")
        opt = QHBoxLayout(opt_box)

        opt.addWidget(QLabel("輸出格式："))
        self._fmt = QComboBox()
        self._fmt.addItems(["mp4", "mov", "gif"])
        self._fmt.currentTextChanged.connect(self._on_fmt_change)
        opt.addWidget(self._fmt)

        opt.addWidget(QLabel("  影片畫質："))
        self._crf = QComboBox()
        self._crf.addItems(list(CRF_MAP.keys()))
        self._crf.setCurrentIndex(1)
        opt.addWidget(self._crf)

        # GIF-specific options (hidden when not gif)
        self._gif_group = QGroupBox("GIF 選項")
        gif_opt = QHBoxLayout(self._gif_group)
        gif_opt.addWidget(QLabel("FPS："))
        self._gif_fps = QSpinBox()
        self._gif_fps.setRange(1, 30)
        self._gif_fps.setValue(10)
        gif_opt.addWidget(self._gif_fps)
        gif_opt.addWidget(QLabel("寬度（px，0=原始）："))
        self._gif_w = QSpinBox()
        self._gif_w.setRange(0, 1920)
        self._gif_w.setSingleStep(80)
        self._gif_w.setValue(480)
        gif_opt.addWidget(self._gif_w)
        gif_opt.addStretch()
        self._gif_group.setVisible(False)

        opt.addStretch()
        opt.addWidget(QLabel("  輸出資料夾："))
        self._out_lbl = QLabel(OUTPUT_DIR)
        self._out_lbl.setStyleSheet("color:#64748b;")
        self._out_lbl.setMaximumWidth(280)
        change_btn = QPushButton("更改…")
        change_btn.clicked.connect(self._pick_outdir)
        opt.addWidget(self._out_lbl)
        opt.addWidget(change_btn)
        root.addWidget(opt_box)
        root.addWidget(self._gif_group)

        # ── progress ──
        self._bar = QProgressBar()
        self._bar.setVisible(False)
        root.addWidget(self._bar)

        # ── buttons ──
        btn_row = QHBoxLayout()
        add_btn = QPushButton("新增檔案")
        add_btn.clicked.connect(self._add_files)
        rm_btn = QPushButton("移除選取")
        rm_btn.clicked.connect(self.table.remove_selected)
        clr_btn = QPushButton("清空")
        clr_btn.clicked.connect(self.table.clear_all)
        self._run_btn = QPushButton("▶  開始轉換")
        self._run_btn.setStyleSheet("background:#0e7490;")
        self._run_btn.clicked.connect(self._start)
        for b in (add_btn, rm_btn, clr_btn):
            btn_row.addWidget(b)
        btn_row.addStretch()
        btn_row.addWidget(self._run_btn)
        root.addLayout(btn_row)

    def _on_fmt_change(self, fmt: str) -> None:
        is_gif = fmt == "gif"
        self._gif_group.setVisible(is_gif)
        self._crf.setEnabled(not is_gif)

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "選擇影片或 GIF", "",
            "影片與 GIF (*.mov *.mp4 *.m4v *.gif)",
        )
        for p in paths:
            self.table.add_file(p)

    def _pick_outdir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "選擇輸出資料夾", OUTPUT_DIR)
        if d:
            self._out_lbl.setText(d)

    def _start(self) -> None:
        if not self.table._paths:
            QMessageBox.warning(self, "提示", "請先新增檔案")
            return
        out_fmt   = self._fmt.currentText()
        crf       = CRF_MAP[self._crf.currentText()]
        gif_fps   = self._gif_fps.value()
        gif_width = self._gif_w.value()
        out_dir   = self._out_lbl.text()

        self._bar.setVisible(True)
        self._bar.setMaximum(len(self.table._paths) * 100)
        self._bar.setValue(0)
        self._run_btn.setEnabled(False)
        self._completed = 0

        self._worker = ConvertWorker(
            list(self.table._paths), out_dir, out_fmt, gif_fps, gif_width, crf
        )
        self._worker.file_progress.connect(self._on_progress)
        self._worker.file_done.connect(self._on_file_done)
        self._worker.all_done.connect(self._on_all_done)
        self._worker.start()

    def _on_progress(self, row: int, pct: int) -> None:
        self._bar.setValue(self._completed * 100 + pct)
        self.table.set_status(row, f"{pct}%", "#0e7490")

    def _on_file_done(self, row: int, err: str) -> None:
        self._completed += 1
        if err:
            self.table.set_status(row, "失敗", "#dc2626")
        else:
            self.table.set_status(row, "完成", "#16a34a")

    def _on_all_done(self) -> None:
        self._bar.setVisible(False)
        self._run_btn.setEnabled(True)
        QMessageBox.information(self, "完成", f"轉換完成，輸出至：\n{self._out_lbl.text()}")

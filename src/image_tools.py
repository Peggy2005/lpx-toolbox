"""Background removal and batch image conversion."""
import os
import threading
from pathlib import Path
from typing import List

OUTPUT_DIR = "/Users/lin/Desktop/lpx-agent/output"
_IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tiff", ".gif"}

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QListWidget, QListWidgetItem, QFileDialog, QMessageBox,
    QProgressBar, QComboBox, QSpinBox, QCheckBox, QGroupBox,
    QSplitter, QScrollArea, QFrame
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QIcon, QImage, QColor, QPalette

from PIL import Image
import io

# rembg is optional
try:
    from rembg import remove as rembg_remove, new_session
    REMBG_OK = True
except ImportError:
    REMBG_OK = False

MODELS = [
    ("birefnet-general（推薦，最高畫質）", "birefnet-general"),
    ("birefnet-portrait（人像專用）",      "birefnet-portrait"),
    ("isnet-general-use（通用高畫質）",    "isnet-general-use"),
    ("u2net_human_seg（人物快速）",        "u2net_human_seg"),
    ("u2net（舊版，速度最快）",            "u2net"),
]
_session_cache: dict = {}


def pil_to_qpixmap(img: Image.Image) -> QPixmap:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    pix = QPixmap()
    pix.loadFromData(buf.read())
    return pix


# ─── Background Removal ──────────────────────────────────────────────────────

class BgRemoveWorker(QThread):
    done = pyqtSignal(object)  # PIL Image
    error = pyqtSignal(str)

    def __init__(self, img: Image.Image, model_id: str):
        super().__init__()
        self.img = img
        self.model_id = model_id

    def run(self):
        try:
            if self.model_id not in _session_cache:
                _session_cache[self.model_id] = new_session(self.model_id)
            session = _session_cache[self.model_id]
            buf = io.BytesIO()
            self.img.save(buf, format="PNG")
            result_bytes = rembg_remove(buf.getvalue(), session=session)
            result = Image.open(io.BytesIO(result_bytes)).convert("RGBA")
            self.done.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class BgRemoveWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._src_img: Image.Image | None = None
        self._result_img: Image.Image | None = None
        self._worker: BgRemoveWorker | None = None
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        title = QLabel("圖片去背工具")
        title.setObjectName("sectionTitle")
        root.addWidget(title)

        if not REMBG_OK:
            warn = QLabel(
                "⚠️  rembg 未安裝，請執行：\n"
                "pip install rembg onnxruntime\n"
                "（首次執行會自動下載模型，約 170 MB）"
            )
            warn.setStyleSheet("color:#b45309; background:#fef9c3; "
                               "padding:10px; border-radius:6px;")
            root.addWidget(warn)

        # preview area
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._src_label = self._make_preview_label("原始圖片")
        self._res_label = self._make_preview_label("去背結果")
        splitter.addWidget(self._src_label)
        splitter.addWidget(self._res_label)
        root.addWidget(splitter, stretch=1)

        # progress
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)   # indeterminate
        self._progress.setVisible(False)
        root.addWidget(self._progress)

        self.setAcceptDrops(True)

        # model selector
        model_row = QHBoxLayout()
        model_row.addWidget(QLabel("去背模型："))
        self._model_combo = QComboBox()
        for label, _ in MODELS:
            self._model_combo.addItem(label)
        self._model_combo.setCurrentIndex(0)
        model_row.addWidget(self._model_combo)
        model_row.addStretch()
        root.addLayout(model_row)

        # buttons
        btn_row = QHBoxLayout()
        open_btn = QPushButton("開啟圖片")
        open_btn.clicked.connect(self._open_image)
        self._remove_btn = QPushButton("▶  執行去背")
        self._remove_btn.setEnabled(False)
        self._remove_btn.clicked.connect(self._run_remove)
        self._save_btn = QPushButton("儲存結果")
        self._save_btn.setEnabled(False)
        self._save_btn.clicked.connect(self._save_result)
        for b in (open_btn, self._remove_btn, self._save_btn):
            btn_row.addWidget(b)
        btn_row.addStretch()
        root.addLayout(btn_row)

    def _make_preview_label(self, text: str) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet("background:#f1f5f9; border:1px solid #cbd5e1; border-radius:6px;")
        v = QVBoxLayout(frame)
        lbl_title = QLabel(text)
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_title.setStyleSheet("color:#64748b; font-size:12px;")
        v.addWidget(lbl_title)
        lbl_img = QLabel()
        lbl_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_img.setMinimumSize(300, 300)
        v.addWidget(lbl_img)
        frame._img_label = lbl_img
        return frame

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if any(os.path.splitext(u.toLocalFile())[1].lower() in _IMG_EXTS for u in urls):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if os.path.splitext(path)[1].lower() in _IMG_EXTS:
                self._load_image(path)
                break
        event.acceptProposedAction()

    def _open_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "選擇圖片", "", "圖片 (*.png *.jpg *.jpeg *.bmp *.webp)"
        )
        if not path:
            return
        self._load_image(path)

    def _load_image(self, path: str):
        self._src_img = Image.open(path).convert("RGBA")
        pix = pil_to_qpixmap(self._src_img)
        self._src_label._img_label.setPixmap(
            pix.scaled(self._src_label._img_label.size(),
                       Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
        )
        self._src_path = path
        self._result_img = None
        self._res_label._img_label.clear()
        self._remove_btn.setEnabled(REMBG_OK)
        self._save_btn.setEnabled(False)

    def _run_remove(self):
        if not self._src_img or not REMBG_OK:
            return
        model_id = MODELS[self._model_combo.currentIndex()][1]
        self._progress.setVisible(True)
        self._remove_btn.setEnabled(False)
        self._worker = BgRemoveWorker(self._src_img, model_id)
        self._worker.done.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_done(self, result: Image.Image):
        self._result_img = result
        pix = pil_to_qpixmap(result)
        # show checkerboard hint by using the label background
        self._res_label.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
            "stop:0 #ccc, stop:0.5 #ccc, stop:0.5 #999, stop:1 #999);"
            "border:1px solid #cbd5e1; border-radius:6px;"
        )
        self._res_label._img_label.setPixmap(
            pix.scaled(self._res_label._img_label.size(),
                       Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
        )
        self._progress.setVisible(False)
        self._remove_btn.setEnabled(True)
        self._save_btn.setEnabled(True)

    def _on_error(self, msg: str):
        self._progress.setVisible(False)
        self._remove_btn.setEnabled(True)
        QMessageBox.critical(self, "去背失敗", msg)

    def _save_result(self):
        if not self._result_img:
            return
        stem = os.path.splitext(os.path.basename(getattr(self, "_src_path", "result")))[0]
        default = os.path.join(OUTPUT_DIR, stem + "_nobg.png")
        path, _ = QFileDialog.getSaveFileName(
            self, "儲存去背圖片", default, "PNG (*.png);;WebP (*.webp)"
        )
        if path:
            self._result_img.save(path)
            QMessageBox.information(self, "完成", f"已儲存：{path}")


# ─── Batch Conversion ────────────────────────────────────────────────────────

FMT_EXTS = {
    "JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp",
    "BMP": ".bmp", "PDF": ".pdf",
}


class BatchWorker(QThread):
    progress = pyqtSignal(int, int)   # current, total
    finished = pyqtSignal(int, int)   # success, failed
    log = pyqtSignal(str)

    def __init__(self, paths: List[str], out_dir: str, fmt: str,
                 quality: int, resize_pct: int, merge_pdf: bool):
        super().__init__()
        self.paths = paths
        self.out_dir = out_dir
        self.fmt = fmt
        self.quality = quality
        self.resize_pct = resize_pct
        self.merge_pdf = merge_pdf

    def run(self):
        ok = fail = 0
        os.makedirs(self.out_dir, exist_ok=True)
        merged_images: List[Image.Image] = []

        for i, src in enumerate(self.paths):
            self.progress.emit(i + 1, len(self.paths))
            try:
                img = Image.open(src)
                if self.resize_pct != 100:
                    w = max(1, int(img.width * self.resize_pct / 100))
                    h = max(1, int(img.height * self.resize_pct / 100))
                    img = img.resize((w, h), Image.LANCZOS)

                if self.merge_pdf and self.fmt == "PDF":
                    merged_images.append(img.convert("RGB"))
                else:
                    stem = Path(src).stem
                    ext = FMT_EXTS[self.fmt]
                    dest = os.path.join(self.out_dir, stem + ext)
                    save_img = img.convert("RGB") if self.fmt in ("JPEG", "BMP") else img
                    kw = {"quality": self.quality} if self.fmt in ("JPEG", "WEBP") else {}
                    save_img.save(dest, format=self.fmt, **kw)
                ok += 1
            except Exception as e:
                self.log.emit(f"✗ {os.path.basename(src)}: {e}")
                fail += 1

        if self.merge_pdf and merged_images:
            out_pdf = os.path.join(self.out_dir, "batch_merged.pdf")
            try:
                merged_images[0].save(
                    out_pdf, save_all=True,
                    append_images=merged_images[1:]
                )
                self.log.emit(f"✓ 合併 PDF 儲存至：{out_pdf}")
            except Exception as e:
                self.log.emit(f"✗ 合併 PDF 失敗：{e}")
                fail += 1
        self.finished.emit(ok, fail)


class DragDropBatchList(QListWidget):
    """Image list that accepts drag-and-drop."""
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setIconSize(QSize(40, 40))
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            for url in e.mimeData().urls():
                path = url.toLocalFile()
                if os.path.splitext(path)[1].lower() in _IMG_EXTS:
                    self._add_file(path)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)

    def _add_file(self, path: str):
        for i in range(self.count()):
            if self.item(i).data(Qt.ItemDataRole.UserRole) == path:
                return
        item = QListWidgetItem(os.path.basename(path))
        item.setData(Qt.ItemDataRole.UserRole, path)
        pix = QPixmap(path)
        if not pix.isNull():
            item.setIcon(QIcon(pix.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatio)))
        self.addItem(item)


class BatchConvertWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._worker: BatchWorker | None = None
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        title = QLabel("批量圖片轉檔合併（可直接拖入圖片）")
        title.setObjectName("sectionTitle")
        root.addWidget(title)

        # file list
        self.file_list = DragDropBatchList()
        root.addWidget(self.file_list, stretch=1)

        # options
        opt_box = QGroupBox("轉換選項")
        opt = QHBoxLayout(opt_box)

        opt.addWidget(QLabel("輸出格式:"))
        self._fmt = QComboBox()
        self._fmt.addItems(list(FMT_EXTS.keys()))
        self._fmt.currentTextChanged.connect(self._on_fmt_change)
        opt.addWidget(self._fmt)

        opt.addWidget(QLabel("品質 (JPEG/WEBP):"))
        self._quality = QSpinBox()
        self._quality.setRange(10, 100)
        self._quality.setValue(90)
        opt.addWidget(self._quality)

        opt.addWidget(QLabel("縮放 %:"))
        self._resize = QSpinBox()
        self._resize.setRange(10, 400)
        self._resize.setValue(100)
        opt.addWidget(self._resize)

        self._merge_check = QCheckBox("合併成單一 PDF（僅 PDF 格式）")
        opt.addWidget(self._merge_check)
        opt.addStretch()
        root.addWidget(opt_box)

        # log
        self._log = QListWidget()
        self._log.setFixedHeight(90)
        self._log.setStyleSheet("font-family:monospace; font-size:12px;")
        root.addWidget(self._log)

        # progress + buttons
        self._bar = QProgressBar()
        self._bar.setVisible(False)
        root.addWidget(self._bar)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("新增圖片")
        add_btn.clicked.connect(self._add_files)
        rm_btn = QPushButton("移除選取")
        rm_btn.clicked.connect(self._remove_selected)
        clr_btn = QPushButton("清空")
        clr_btn.clicked.connect(self.file_list.clear)
        self._run_btn = QPushButton("▶  開始轉換")
        self._run_btn.setStyleSheet("background:#0891b2;")
        self._run_btn.clicked.connect(self._start)
        for b in (add_btn, rm_btn, clr_btn):
            btn_row.addWidget(b)
        btn_row.addStretch()
        btn_row.addWidget(self._run_btn)
        root.addLayout(btn_row)

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "選擇圖片", "",
            "圖片 (*.png *.jpg *.jpeg *.bmp *.webp *.tiff *.gif)"
        )
        for p in paths:
            self.file_list._add_file(p)

    def _remove_selected(self):
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def _on_fmt_change(self, fmt: str):
        self._merge_check.setEnabled(fmt == "PDF")
        self._quality.setEnabled(fmt in ("JPEG", "WEBP"))

    def _start(self):
        if self.file_list.count() == 0:
            QMessageBox.warning(self, "提示", "請先新增圖片")
            return
        out_dir = QFileDialog.getExistingDirectory(self, "選擇輸出資料夾", OUTPUT_DIR)
        if not out_dir:
            return
        paths = [
            self.file_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.file_list.count())
        ]
        self._log.clear()
        self._bar.setVisible(True)
        self._bar.setMaximum(len(paths))
        self._bar.setValue(0)
        self._run_btn.setEnabled(False)
        self._worker = BatchWorker(
            paths, out_dir,
            self._fmt.currentText(),
            self._quality.value(),
            self._resize.value(),
            self._merge_check.isChecked() and self._fmt.currentText() == "PDF",
        )
        self._worker.progress.connect(lambda cur, tot: self._bar.setValue(cur))
        self._worker.log.connect(lambda msg: self._log.addItem(msg))
        self._worker.finished.connect(self._on_done)
        self._worker.start()

    def _on_done(self, ok: int, fail: int):
        self._bar.setVisible(False)
        self._run_btn.setEnabled(True)
        QMessageBox.information(
            self, "轉換完成",
            f"成功：{ok} 張　失敗：{fail} 張"
        )

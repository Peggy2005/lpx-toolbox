"""File compression — images, PDF, PPTX / DOCX / XLSX."""
import io
import os
import zipfile
from pathlib import Path
from typing import List

import fitz
from PIL import Image
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QMessageBox, QProgressBar,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

OUTPUT_DIR = "/Users/lin/Desktop/lpx-agent/output"

IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tiff", ".gif"}
PDF_EXTS = {".pdf"}
ZIP_EXTS = {".pptx", ".docx", ".xlsx"}   # Office Open XML (ZIP-based)
ALL_EXTS = IMG_EXTS | PDF_EXTS | ZIP_EXTS

# (jpeg_quality, scale_percent)
PRESETS = {
    "輕壓縮（畫質優先）": (85, 100),
    "標準（推薦）":        (70, 100),
    "強力（最小體積）":    (50, 85),
}


def fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 ** 2:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 ** 2:.2f} MB"


# ── per-format compressors ────────────────────────────────────────────────────

def _compress_image(src: str, dst: str, quality: int, scale: int) -> None:
    img = Image.open(src)
    if scale != 100:
        w = max(1, int(img.width * scale / 100))
        h = max(1, int(img.height * scale / 100))
        img = img.resize((w, h), Image.LANCZOS)
    ext = Path(dst).suffix.lower()
    if ext in (".jpg", ".jpeg"):
        img.convert("RGB").save(dst, "JPEG", quality=quality, optimize=True)
    elif ext == ".webp":
        img.save(dst, "WEBP", quality=quality)
    elif ext == ".png":
        img.save(dst, "PNG", optimize=True, compress_level=9)
    else:
        img.save(dst)


def _compress_pdf(src: str, dst: str, quality: int, scale: int) -> None:
    doc = fitz.open(src)
    if quality <= 75:
        seen: set = set()
        for page in doc:
            for info in page.get_images(full=True):
                xref = info[0]
                if xref in seen:
                    continue
                seen.add(xref)
                try:
                    raw = doc.extract_image(xref)
                    img = Image.open(io.BytesIO(raw["image"]))
                    if scale != 100:
                        w = max(1, int(img.width * scale / 100))
                        h = max(1, int(img.height * scale / 100))
                        img = img.resize((w, h), Image.LANCZOS)
                    buf = io.BytesIO()
                    img.convert("RGB").save(buf, "JPEG", quality=quality)
                    doc.update_stream(xref, buf.getvalue())
                except Exception:
                    pass
    doc.save(dst, garbage=4, deflate=True, clean=True)
    doc.close()


def _compress_office(src: str, dst: str, quality: int, scale: int) -> None:
    """Recompress images embedded in PPTX / DOCX / XLSX (all are ZIP)."""
    img_sfx = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tiff"}
    with zipfile.ZipFile(src, "r") as zin, \
         zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            sfx = Path(item.filename).suffix.lower()
            if sfx in img_sfx:
                try:
                    img = Image.open(io.BytesIO(data))
                    if scale != 100:
                        w = max(1, int(img.width * scale / 100))
                        h = max(1, int(img.height * scale / 100))
                        img = img.resize((w, h), Image.LANCZOS)
                    buf = io.BytesIO()
                    if sfx == ".png":
                        img.save(buf, "PNG", optimize=True, compress_level=9)
                    else:
                        img.convert("RGB").save(buf, "JPEG", quality=quality)
                    data = buf.getvalue()
                except Exception:
                    pass
            zout.writestr(item, data)


def compress_file(src: str, dst: str, quality: int, scale: int) -> None:
    ext = Path(src).suffix.lower()
    if ext in IMG_EXTS:
        _compress_image(src, dst, quality, scale)
    elif ext in PDF_EXTS:
        _compress_pdf(src, dst, quality, scale)
    elif ext in ZIP_EXTS:
        _compress_office(src, dst, quality, scale)
    else:
        raise ValueError(f"不支援的格式：{ext}")


# ── worker thread ─────────────────────────────────────────────────────────────

class CompressWorker(QThread):
    file_done = pyqtSignal(int, int, int, str)   # row, orig_bytes, new_bytes, err
    all_done  = pyqtSignal()

    def __init__(self, files: List[str], out_dir: str, quality: int, scale: int):
        super().__init__()
        self.files   = files
        self.out_dir = out_dir
        self.quality = quality
        self.scale   = scale

    def run(self) -> None:
        import shutil
        os.makedirs(self.out_dir, exist_ok=True)
        for i, src in enumerate(self.files):
            orig = os.path.getsize(src)
            stem = Path(src).stem
            ext  = Path(src).suffix
            dst  = os.path.join(self.out_dir, stem + "_compressed" + ext)
            try:
                compress_file(src, dst, self.quality, self.scale)
                new = os.path.getsize(dst)
                if new >= orig:
                    # compressed is not smaller — keep original
                    shutil.copy2(src, dst)
                    new = orig
                self.file_done.emit(i, orig, new, "")
            except Exception as e:
                self.file_done.emit(i, orig, 0, str(e))
        self.all_done.emit()


# ── drag-drop table ───────────────────────────────────────────────────────────

class DropTable(QTableWidget):
    def __init__(self):
        super().__init__(0, 5)
        self.setHorizontalHeaderLabels(["檔案名稱", "類型", "原始大小", "壓縮後", "縮減率"])
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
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
        self.setItem(row, 0, QTableWidgetItem(Path(path).name))
        self.setItem(row, 1, QTableWidgetItem(ext.upper().lstrip(".")))
        self.setItem(row, 2, QTableWidgetItem(fmt_size(os.path.getsize(path))))
        self.setItem(row, 3, QTableWidgetItem("—"))
        self.setItem(row, 4, QTableWidgetItem("—"))

    def update_result(self, row: int, orig: int, new: int, err: str) -> None:
        if err:
            for col in (3, 4):
                item = self.item(row, col)
                item.setText("錯誤")
                item.setForeground(QBrush(QColor("#dc2626")))
            return
        self.item(row, 3).setText(fmt_size(new))
        ratio = (1 - new / orig) * 100 if orig else 0
        if ratio <= 0:
            label = "已最佳"
            color = "#64748b"
        else:
            label = f"↓ {ratio:.1f}%"
            color = "#16a34a"
        pct = QTableWidgetItem(label)
        pct.setForeground(QBrush(QColor(color)))
        self.setItem(row, 4, pct)

    def remove_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.selectedIndexes()}, reverse=True)
        for row in rows:
            self.removeRow(row)
            self._paths.pop(row)

    def clear_all(self) -> None:
        self.setRowCount(0)
        self._paths.clear()


# ── main widget ───────────────────────────────────────────────────────────────

class CompressWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._worker: CompressWorker | None = None
        self._out_dir = OUTPUT_DIR
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        title = QLabel("檔案壓縮（圖片 / PDF / PPTX / DOCX / XLSX）")
        title.setObjectName("sectionTitle")
        root.addWidget(title)

        hint = QLabel("將檔案拖入下方，或點擊「新增檔案」。輸出檔名會加上 _compressed 後綴。")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.table = DropTable()
        root.addWidget(self.table, stretch=1)

        opt_box = QGroupBox("壓縮設定")
        opt = QHBoxLayout(opt_box)
        opt.addWidget(QLabel("壓縮強度："))
        self._preset = QComboBox()
        self._preset.addItems(list(PRESETS.keys()))
        self._preset.setCurrentIndex(1)
        opt.addWidget(self._preset)
        opt.addStretch()
        opt.addWidget(QLabel("輸出資料夾："))
        self._out_lbl = QLabel(self._out_dir)
        self._out_lbl.setStyleSheet("color:#64748b;")
        self._out_lbl.setMaximumWidth(300)
        change_btn = QPushButton("更改…")
        change_btn.clicked.connect(self._pick_outdir)
        opt.addWidget(self._out_lbl)
        opt.addWidget(change_btn)
        root.addWidget(opt_box)

        self._bar = QProgressBar()
        self._bar.setVisible(False)
        root.addWidget(self._bar)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("新增檔案")
        add_btn.clicked.connect(self._add_files)
        rm_btn = QPushButton("移除選取")
        rm_btn.clicked.connect(self.table.remove_selected)
        clr_btn = QPushButton("清空")
        clr_btn.clicked.connect(self.table.clear_all)
        self._run_btn = QPushButton("▶  開始壓縮")
        self._run_btn.setStyleSheet("background:#7c3aed;")
        self._run_btn.clicked.connect(self._start)
        for b in (add_btn, rm_btn, clr_btn):
            btn_row.addWidget(b)
        btn_row.addStretch()
        btn_row.addWidget(self._run_btn)
        root.addLayout(btn_row)

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "選擇檔案", "",
            "支援檔案 (*.png *.jpg *.jpeg *.bmp *.webp *.tiff *.gif "
            "*.pdf *.pptx *.docx *.xlsx)",
        )
        for p in paths:
            self.table.add_file(p)

    def _pick_outdir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "選擇輸出資料夾", self._out_dir)
        if d:
            self._out_dir = d
            self._out_lbl.setText(d)

    def _start(self) -> None:
        if not self.table._paths:
            QMessageBox.warning(self, "提示", "請先新增檔案")
            return
        quality, scale = PRESETS[self._preset.currentText()]
        self._bar.setVisible(True)
        self._bar.setMaximum(len(self.table._paths))
        self._bar.setValue(0)
        self._run_btn.setEnabled(False)
        self._worker = CompressWorker(
            list(self.table._paths), self._out_dir, quality, scale
        )
        self._worker.file_done.connect(self._on_file_done)
        self._worker.all_done.connect(self._on_all_done)
        self._worker.start()

    def _on_file_done(self, row: int, orig: int, new: int, err: str) -> None:
        self._bar.setValue(row + 1)
        self.table.update_result(row, orig, new, err)

    def _on_all_done(self) -> None:
        self._bar.setVisible(False)
        self._run_btn.setEnabled(True)
        QMessageBox.information(self, "完成", f"壓縮完成，輸出至：\n{self._out_dir}")

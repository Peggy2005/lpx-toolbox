"""PDF merge and image-to-PDF tools."""
import os
from typing import List

OUTPUT_DIR = "/Users/lin/Desktop/lpx-agent/output"

import fitz
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QListWidget, QListWidgetItem, QFileDialog, QMessageBox,
    QAbstractItemView, QSplitter, QFrame, QGroupBox, QCheckBox,
    QSpinBox, QComboBox
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QPixmap, QImage


class DragDropList(QListWidget):
    """List widget that accepts dragged PDF files."""
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setIconSize(QSize(60, 80))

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
                if path.lower().endswith(".pdf"):
                    self._add_pdf(path)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)

    def _add_pdf(self, path: str):
        for i in range(self.count()):
            if self.item(i).data(Qt.ItemDataRole.UserRole) == path:
                return
        item = QListWidgetItem(os.path.basename(path))
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setToolTip(path)
        try:
            doc = fitz.open(path)
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(0.25, 0.25))
            img = QImage(pix.samples_mv, pix.width, pix.height,
                         pix.stride, QImage.Format.Format_RGB888)
            item.setIcon(QIcon(QPixmap.fromImage(img)))
            item.setText(f"{os.path.basename(path)}  ({len(doc)}頁)")
            doc.close()
        except Exception:
            pass
        self.addItem(item)


class DragDropImageList(QListWidget):
    """List widget that accepts dragged image files."""
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setIconSize(QSize(60, 60))

    _IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            for url in e.mimeData().urls():
                path = url.toLocalFile()
                if os.path.splitext(path)[1].lower() in self._IMG_EXTS:
                    self._add_image(path)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)

    def _add_image(self, path: str):
        for i in range(self.count()):
            if self.item(i).data(Qt.ItemDataRole.UserRole) == path:
                return
        item = QListWidgetItem(os.path.basename(path))
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setToolTip(path)
        pix = QPixmap(path)
        if not pix.isNull():
            item.setIcon(QIcon(pix.scaled(60, 60, Qt.AspectRatioMode.KeepAspectRatio)))
        self.addItem(item)

    def _add_pdf(self, path: str):
        for i in range(self.count()):
            if self.item(i).data(Qt.ItemDataRole.UserRole) == path:
                return  # deduplicate
        item = QListWidgetItem(os.path.basename(path))
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setToolTip(path)
        # thumbnail of first page
        try:
            doc = fitz.open(path)
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(0.25, 0.25))
            img = QImage(pix.samples_mv, pix.width, pix.height,
                         pix.stride, QImage.Format.Format_RGB888)
            item.setIcon(QIcon(QPixmap.fromImage(img)))
            item.setText(f"{os.path.basename(path)}  ({len(doc)}頁)")
            doc.close()
        except Exception:
            pass
        self.addItem(item)


class PDFMergeWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        title = QLabel("PDF 合併工具")
        title.setObjectName("sectionTitle")
        root.addWidget(title)

        hint = QLabel("拖入 PDF 檔案或點擊「新增 PDF」，拖曳列表調整順序，完成後點擊合併。")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.file_list = DragDropList()
        root.addWidget(self.file_list)

        # --- image insertion section ---
        img_box = QGroupBox("新增圖片頁（拖入圖片或點擊新增，自動轉 PDF 頁插入末尾）")
        img_layout = QVBoxLayout(img_box)
        self.img_list = DragDropImageList()
        img_layout.addWidget(self.img_list)
        img_btn_row = QHBoxLayout()
        add_img_btn = QPushButton("新增圖片")
        add_img_btn.clicked.connect(self._add_images)
        rm_img_btn = QPushButton("移除選取")
        rm_img_btn.clicked.connect(lambda: self._remove_selected(self.img_list))
        img_btn_row.addWidget(add_img_btn)
        img_btn_row.addWidget(rm_img_btn)
        img_btn_row.addStretch()
        img_layout.addLayout(img_btn_row)
        root.addWidget(img_box)

        # --- button row ---
        btn_row = QHBoxLayout()
        add_btn = QPushButton("新增 PDF")
        add_btn.clicked.connect(self._add_pdfs)
        rm_btn = QPushButton("移除選取")
        rm_btn.clicked.connect(lambda: self._remove_selected(self.file_list))
        up_btn = QPushButton("↑ 上移")
        up_btn.clicked.connect(self._move_up)
        dn_btn = QPushButton("↓ 下移")
        dn_btn.clicked.connect(self._move_down)
        merge_btn = QPushButton("▶  合併並儲存")
        merge_btn.setStyleSheet("background:#16a34a;")
        merge_btn.clicked.connect(self._merge)
        for b in (add_btn, rm_btn, up_btn, dn_btn):
            btn_row.addWidget(b)
        btn_row.addStretch()
        btn_row.addWidget(merge_btn)
        root.addLayout(btn_row)

    def _add_pdfs(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "選擇 PDF", "", "PDF (*.pdf)"
        )
        for p in paths:
            self.file_list._add_pdf(p)

    def _add_images(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "選擇圖片", "", "圖片 (*.png *.jpg *.jpeg *.bmp *.webp)"
        )
        for p in paths:
            item = QListWidgetItem(os.path.basename(p))
            item.setData(Qt.ItemDataRole.UserRole, p)
            item.setToolTip(p)
            pix = QPixmap(p)
            if not pix.isNull():
                item.setIcon(QIcon(pix.scaled(60, 60, Qt.AspectRatioMode.KeepAspectRatio)))
            self.img_list.addItem(item)

    def _remove_selected(self, lst: QListWidget):
        for item in lst.selectedItems():
            lst.takeItem(lst.row(item))

    def _move_up(self):
        row = self.file_list.currentRow()
        if row > 0:
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(row - 1, item)
            self.file_list.setCurrentRow(row - 1)

    def _move_down(self):
        row = self.file_list.currentRow()
        if row < self.file_list.count() - 1:
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(row + 1, item)
            self.file_list.setCurrentRow(row + 1)

    def _merge(self):
        pdf_paths = [
            self.file_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.file_list.count())
        ]
        img_paths = [
            self.img_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.img_list.count())
        ]
        if not pdf_paths and not img_paths:
            QMessageBox.warning(self, "提示", "請先新增 PDF 或圖片")
            return
        out_path, _ = QFileDialog.getSaveFileName(
            self, "合併儲存位置",
            os.path.join(OUTPUT_DIR, "merged.pdf"),
            "PDF (*.pdf)"
        )
        if not out_path:
            return
        try:
            result = fitz.open()
            for path in pdf_paths:
                doc = fitz.open(path)
                result.insert_pdf(doc)
                doc.close()
            for img_path in img_paths:
                img_doc = fitz.open()
                pix = fitz.Pixmap(img_path)
                page = img_doc.new_page(width=pix.width, height=pix.height)
                page.insert_image(page.rect, pixmap=pix)
                result.insert_pdf(img_doc)
                img_doc.close()
            result.save(out_path, garbage=4, deflate=True)
            result.close()
            QMessageBox.information(
                self, "完成",
                f"已合併 {len(pdf_paths)} 個 PDF + {len(img_paths)} 張圖片\n儲存至：{out_path}"
            )
        except Exception as e:
            QMessageBox.critical(self, "錯誤", str(e))

"""PDF Editor: render pages, overlay text/image/shapes, save back to PDF."""
import os
from typing import Optional

import fitz  # PyMuPDF
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QToolButton, QButtonGroup,
    QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QGraphicsTextItem, QGraphicsRectItem, QGraphicsEllipseItem,
    QFileDialog, QInputDialog, QColorDialog, QPushButton,
    QLabel, QSpinBox, QListWidget, QListWidgetItem, QSplitter,
    QGraphicsItem, QGraphicsLineItem, QMessageBox, QFontComboBox,
    QFrame, QScrollArea
)
from PyQt6.QtGui import (
    QPixmap, QImage, QColor, QFont, QPen, QBrush, QIcon,
    QTransform, QPainter, QKeySequence, QShortcut
)
from PyQt6.QtCore import Qt, QRectF, QPointF, QSizeF, QSize

OUTPUT_DIR = "/Users/lin/Desktop/lpx-agent/output"
RENDER_SCALE = 2.0   # 144 DPI display
TOOL_SELECT = 0
TOOL_TEXT   = 1
TOOL_IMAGE  = 2
TOOL_RECT   = 3
TOOL_ELLIPSE = 4

KEY_TYPE  = 0   # QGraphicsItem custom data keys
KEY_PDF_X = 1
KEY_PDF_Y = 2
KEY_IMG_PATH = 3
GRIP_HALF = 5


class ResizeGrip(QGraphicsRectItem):
    """Corner drag handle that resizes its parent annotation item."""

    _CURSORS = {
        'tl': Qt.CursorShape.SizeFDiagCursor,
        'br': Qt.CursorShape.SizeFDiagCursor,
        'tr': Qt.CursorShape.SizeBDiagCursor,
        'bl': Qt.CursorShape.SizeBDiagCursor,
    }
    _SIGNS = {'br': (1, 1), 'bl': (-1, 1), 'tr': (1, -1), 'tl': (-1, -1)}

    def __init__(self, corner: str, target: QGraphicsItem):
        h = GRIP_HALF
        super().__init__(-h, -h, h * 2, h * 2)
        self.corner = corner
        self.target = target
        self.setParentItem(target)
        self.setBrush(QBrush(QColor("#2563eb")))
        self.setPen(QPen(QColor("white"), 1))
        self.setZValue(9999)
        self.setCursor(self._CURSORS[corner])
        self._update_pos()

    def _update_pos(self):
        br = self.target.boundingRect()
        pos = {'tl': br.topLeft(), 'tr': br.topRight(),
               'bl': br.bottomLeft(), 'br': br.bottomRight()}[self.corner]
        self.setPos(pos)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.scenePos()
            self._start_scale = self.target.scale() or 1.0
            br = self.target.boundingRect()
            self._ref = max(br.width(), br.height()) * self._start_scale or 1.0
            event.accept()

    def mouseMoveEvent(self, event):
        if not hasattr(self, '_start'):
            return
        delta = event.scenePos() - self._start
        sx, sy = self._SIGNS[self.corner]
        d = delta.x() * sx + delta.y() * sy
        new_scale = max(0.05, self._start_scale + d / self._ref)
        self.target.setScale(new_scale)
        self._update_pos()
        event.accept()

    def mouseReleaseEvent(self, event):
        if hasattr(self, '_start'):
            del self._start
        event.accept()


class PDFCanvas(QGraphicsView):
    def __init__(self, parent_editor):
        super().__init__()
        self.editor = parent_editor
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setBackgroundBrush(QBrush(QColor("#e2e8f0")))
        self._drag_start: Optional[QPointF] = None
        self._rubber: Optional[QGraphicsItem] = None
        self._grips: list = []
        self.scene.selectionChanged.connect(self._update_grips)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if any(u.toLocalFile().lower().endswith(".pdf") for u in urls):
                event.acceptProposedAction()
                return
        event.ignore()

    def _clear_grips(self):
        for g in self._grips:
            g.setParentItem(None)
            if g.scene():
                self.scene.removeItem(g)
        self._grips.clear()

    def _update_grips(self):
        self._clear_grips()
        for item in self.scene.selectedItems():
            if item.data(KEY_TYPE) in ('text', 'image', 'rect', 'ellipse'):
                for corner in ('tl', 'tr', 'bl', 'br'):
                    self._grips.append(ResizeGrip(corner, item))

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".pdf"):
                self.editor._open_pdf_path(path)
                break
        event.acceptProposedAction()

    def mousePressEvent(self, event):
        tool = self.editor.current_tool
        pos = self.mapToScene(event.position().toPoint())
        if tool == TOOL_SELECT:
            super().mousePressEvent(event)
        elif tool == TOOL_TEXT:
            self._add_text(pos)
        elif tool == TOOL_IMAGE:
            self._add_image(pos)
        elif tool in (TOOL_RECT, TOOL_ELLIPSE):
            self._drag_start = pos
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        tool = self.editor.current_tool
        if tool in (TOOL_RECT, TOOL_ELLIPSE) and self._drag_start:
            pos = self.mapToScene(event.position().toPoint())
            if self._rubber:
                self.scene.removeItem(self._rubber)
            rect = QRectF(self._drag_start, pos).normalized()
            pen = QPen(QColor(self.editor.draw_color), 2, Qt.PenStyle.DashLine)
            if tool == TOOL_RECT:
                self._rubber = self.scene.addRect(rect, pen)
            else:
                self._rubber = self.scene.addEllipse(rect, pen)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        tool = self.editor.current_tool
        if tool in (TOOL_RECT, TOOL_ELLIPSE) and self._drag_start:
            pos = self.mapToScene(event.position().toPoint())
            if self._rubber:
                self.scene.removeItem(self._rubber)
                self._rubber = None
            rect = QRectF(self._drag_start, pos).normalized()
            if rect.width() > 4 and rect.height() > 4:
                self._finish_shape(tool, rect)
            self._drag_start = None
        else:
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete:
            for item in self.scene.selectedItems():
                if item.data(KEY_TYPE) is not None:
                    self.scene.removeItem(item)
        else:
            super().keyPressEvent(event)

    # ── helpers ──────────────────────────────────────────────────────────
    def _add_text(self, pos: QPointF):
        text, ok = QInputDialog.getMultiLineText(self, "新增文字", "輸入文字：")
        if not ok or not text.strip():
            return
        item = self.scene.addText(text, QFont("Arial", self.editor.font_size))
        item.setDefaultTextColor(QColor(self.editor.draw_color))
        item.setPos(pos)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        item.setData(KEY_TYPE, "text")

    def _add_image(self, pos: QPointF):
        path, _ = QFileDialog.getOpenFileName(
            self, "選擇圖片", "", "圖片 (*.png *.jpg *.jpeg *.bmp *.webp)"
        )
        if not path:
            return
        pix = QPixmap(path)
        if pix.isNull():
            return
        # scale down if larger than 400px wide
        if pix.width() > 400:
            pix = pix.scaledToWidth(400, Qt.TransformationMode.SmoothTransformation)
        item = self.scene.addPixmap(pix)
        item.setPos(pos)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        item.setData(KEY_TYPE, "image")
        item.setData(KEY_IMG_PATH, path)

    def _finish_shape(self, tool: int, rect: QRectF):
        pen = QPen(QColor(self.editor.draw_color), self.editor.line_width)
        brush = QBrush(Qt.BrushStyle.NoBrush)
        if tool == TOOL_RECT:
            item = self.scene.addRect(rect, pen, brush)
            item.setData(KEY_TYPE, "rect")
        else:
            item = self.scene.addEllipse(rect, pen, brush)
            item.setData(KEY_TYPE, "ellipse")
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)


class PDFEditorWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.pdf_doc: Optional[fitz.Document] = None
        self.pdf_path: str = ""
        self.current_page = 0
        self.current_tool = TOOL_SELECT
        self.draw_color = "#e53e3e"
        self.font_size = 14
        self.line_width = 2
        # page → list of QGraphicsItem (saved when switching pages)
        self.page_items: dict[int, list] = {}
        self._build_ui()

    # ── UI construction ──────────────────────────────────────────────────
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._build_toolbar())
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_page_list())
        self.canvas = PDFCanvas(self)
        splitter.addWidget(self.canvas)
        splitter.setStretchFactor(1, 4)
        root.addWidget(splitter)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if any(u.toLocalFile().lower().endswith(".pdf") for u in urls):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".pdf"):
                self._open_pdf_path(path)
                break
        event.acceptProposedAction()

    def _build_toolbar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(48)
        bar.setStyleSheet("background:#f8fafc; border-bottom:1px solid #e2e8f0;")
        h = QHBoxLayout(bar)
        h.setContentsMargins(8, 4, 8, 4)
        h.setSpacing(6)

        open_btn = QPushButton("開啟 PDF")
        open_btn.clicked.connect(self._open_pdf)
        overwrite_btn = QPushButton("儲存（覆蓋）")
        overwrite_btn.setToolTip("直接覆蓋原檔 (⌘⇧S)")
        overwrite_btn.setStyleSheet("background:#16a34a;")
        overwrite_btn.clicked.connect(self._save_overwrite)
        save_btn = QPushButton("另存新檔")
        save_btn.setToolTip("另存到指定路徑 (⌘S)")
        save_btn.clicked.connect(self._save_pdf)
        h.addWidget(open_btn)
        h.addWidget(overwrite_btn)
        h.addWidget(save_btn)
        h.addSpacing(16)

        QShortcut(QKeySequence("Ctrl+S"), self).activated.connect(self._save_pdf)
        QShortcut(QKeySequence("Ctrl+Shift+S"), self).activated.connect(self._save_overwrite)

        self._tool_group = QButtonGroup(self)
        tools = [
            ("▶ 選取", TOOL_SELECT),
            ("T 文字", TOOL_TEXT),
            ("🖼 圖片", TOOL_IMAGE),
            ("□ 矩形", TOOL_RECT),
            ("○ 圓形", TOOL_ELLIPSE),
        ]
        for label, tid in tools:
            btn = QToolButton()
            btn.setText(label)
            btn.setCheckable(True)
            btn.setFixedHeight(34)
            btn.clicked.connect(lambda _, t=tid: self._set_tool(t))
            self._tool_group.addButton(btn, tid)
            h.addWidget(btn)
        self._tool_group.button(TOOL_SELECT).setChecked(True)

        h.addSpacing(16)
        h.addWidget(QLabel("顏色:"))
        self._color_btn = QPushButton()
        self._color_btn.setFixedSize(28, 28)
        self._color_btn.setStyleSheet(f"background:{self.draw_color}; border-radius:4px;")
        self._color_btn.clicked.connect(self._pick_color)
        h.addWidget(self._color_btn)

        h.addWidget(QLabel("字級:"))
        self._font_spin = QSpinBox()
        self._font_spin.setRange(6, 72)
        self._font_spin.setValue(self.font_size)
        self._font_spin.valueChanged.connect(lambda v: setattr(self, "font_size", v))
        h.addWidget(self._font_spin)

        h.addWidget(QLabel("線寬:"))
        self._lw_spin = QSpinBox()
        self._lw_spin.setRange(1, 10)
        self._lw_spin.setValue(self.line_width)
        self._lw_spin.valueChanged.connect(lambda v: setattr(self, "line_width", v))
        h.addWidget(self._lw_spin)
        h.addStretch()
        return bar

    def _build_page_list(self) -> QWidget:
        w = QWidget()
        w.setFixedWidth(130)
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 4, 4, 4)
        lbl = QLabel("頁面")
        lbl.setObjectName("sectionTitle")
        v.addWidget(lbl)
        self.page_list = QListWidget()
        self.page_list.setIconSize(QSize(90, 120))
        self.page_list.currentRowChanged.connect(self._go_to_page)
        v.addWidget(self.page_list)
        return w

    # ── PDF operations ────────────────────────────────────────────────────
    def _open_pdf(self):
        path, _ = QFileDialog.getOpenFileName(self, "開啟 PDF", "", "PDF (*.pdf)")
        if path:
            self._open_pdf_path(path)

    def _open_pdf_path(self, path: str):
        self.pdf_path = path
        self.pdf_doc = fitz.open(path)
        self.page_items = {}
        self.current_page = 0
        self._populate_thumbnails()
        self._render_page(0)

    def _populate_thumbnails(self):
        self.page_list.clear()
        for i, page in enumerate(self.pdf_doc):
            mat = fitz.Matrix(0.3, 0.3)
            pix = page.get_pixmap(matrix=mat)
            img = QImage(pix.samples_mv, pix.width, pix.height,
                         pix.stride, QImage.Format.Format_RGB888)
            item = QListWidgetItem(f"第 {i+1} 頁")
            item.setIcon(QIcon(QPixmap.fromImage(img)))
            self.page_list.addItem(item)

    def _render_page(self, page_no: int):
        if not self.pdf_doc:
            return
        self._save_current_items()
        self.current_page = page_no
        self.canvas._grips.clear()
        self.canvas.scene.clear()

        page = self.pdf_doc[page_no]
        mat = fitz.Matrix(RENDER_SCALE, RENDER_SCALE)
        pix = page.get_pixmap(matrix=mat)
        img = QImage(pix.samples_mv, pix.width, pix.height,
                     pix.stride, QImage.Format.Format_RGB888)
        bg = self.canvas.scene.addPixmap(QPixmap.fromImage(img))
        bg.setZValue(-1)
        self.canvas.setSceneRect(QRectF(0, 0, pix.width, pix.height))
        self.canvas.fitInView(bg, Qt.AspectRatioMode.KeepAspectRatio)
        self._restore_items(page_no)

    def _save_current_items(self):
        items = [i for i in self.canvas.scene.items()
                 if i.data(KEY_TYPE) is not None]
        self.page_items[self.current_page] = items

    def _restore_items(self, page_no: int):
        # Items are still in the scene dict — just re-add them
        for item in self.page_items.get(page_no, []):
            if item.scene() is None:
                self.canvas.scene.addItem(item)

    def _go_to_page(self, row: int):
        if self.pdf_doc and 0 <= row < len(self.pdf_doc):
            self._render_page(row)

    def _save_overwrite(self):
        if not self.pdf_doc:
            QMessageBox.warning(self, "提示", "請先開啟 PDF")
            return
        try:
            import tempfile, shutil
            self._save_current_items()
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp_path = tmp.name
            self._write_pdf(tmp_path)
            self.pdf_doc.close()
            shutil.move(tmp_path, self.pdf_path)
            self.pdf_doc = fitz.open(self.pdf_path)
            QMessageBox.information(self, "完成", f"已覆蓋儲存：\n{self.pdf_path}")
        except Exception as e:
            QMessageBox.critical(self, "儲存失敗", str(e))

    def _save_pdf(self):
        if not self.pdf_doc:
            QMessageBox.warning(self, "提示", "請先開啟 PDF")
            return
        try:
            self._save_current_items()
            stem = os.path.splitext(os.path.basename(self.pdf_path))[0]
            default_out = os.path.join(OUTPUT_DIR, stem + "_edited.pdf")
            out_path, _ = QFileDialog.getSaveFileName(
                self, "另存 PDF", default_out, "PDF (*.pdf)"
            )
            if not out_path:
                return
            self._write_pdf(out_path)
            QMessageBox.information(self, "完成", f"已儲存至：\n{out_path}")
        except Exception as e:
            QMessageBox.critical(self, "儲存失敗", str(e))

    def _write_pdf(self, out_path: str):
        doc = fitz.open(self.pdf_path)
        for page_no, items in self.page_items.items():
            page = doc[page_no]
            for item in items:
                kind = item.data(KEY_TYPE)
                pos = item.pos()
                sc = item.scale() or 1.0
                x_pt = pos.x() / RENDER_SCALE
                y_pt = pos.y() / RENDER_SCALE
                if kind == "text":
                    ti: QGraphicsTextItem = item
                    font = ti.font()
                    color = ti.defaultTextColor()
                    scaled_fs = font.pointSize() * sc
                    page.insert_text(
                        fitz.Point(x_pt, y_pt + scaled_fs),
                        ti.toPlainText(),
                        fontsize=scaled_fs,
                        color=(color.redF(), color.greenF(), color.blueF()),
                    )
                elif kind == "image":
                    img_path = item.data(KEY_IMG_PATH)
                    br = item.boundingRect()
                    w_pt = br.width() * sc / RENDER_SCALE
                    h_pt = br.height() * sc / RENDER_SCALE
                    rect = fitz.Rect(x_pt, y_pt, x_pt + w_pt, y_pt + h_pt)
                    try:
                        page.insert_image(rect, filename=img_path)
                    except Exception:
                        pass
                elif kind in ("rect", "ellipse"):
                    br = item.boundingRect()
                    r = fitz.Rect(
                        x_pt + br.x() * sc / RENDER_SCALE,
                        y_pt + br.y() * sc / RENDER_SCALE,
                        x_pt + (br.x() + br.width()) * sc / RENDER_SCALE,
                        y_pt + (br.y() + br.height()) * sc / RENDER_SCALE,
                    )
                    pen: QPen = item.pen()
                    c = pen.color()
                    col = (c.redF(), c.greenF(), c.blueF())
                    if kind == "rect":
                        page.draw_rect(r, color=col, width=pen.width())
                    else:
                        page.draw_oval(r, color=col, width=pen.width())
        doc.save(out_path, garbage=4, deflate=True)
        doc.close()

    # ── tool helpers ─────────────────────────────────────────────────────
    def _set_tool(self, tool: int):
        self.current_tool = tool
        cursor = Qt.CursorShape.ArrowCursor if tool == TOOL_SELECT else Qt.CursorShape.CrossCursor
        self.canvas.setCursor(cursor)

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self.draw_color), self)
        if c.isValid():
            self.draw_color = c.name()
            self._color_btn.setStyleSheet(
                f"background:{self.draw_color}; border-radius:4px;"
            )

from PyQt6.QtWidgets import (
    QMainWindow, QTabWidget, QStatusBar, QWidget
)
from PyQt6.QtCore import Qt
from pdf_editor import PDFEditorWidget
from pdf_tools import PDFMergeWidget
from image_tools import BgRemoveWidget, BatchConvertWidget
from compress_tools import CompressWidget
from video_tools import VideoConvertWidget


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LPX 工具箱 — PDF 編輯 / 圖片處理")
        self.setMinimumSize(1280, 820)
        self._build_ui()
        self._apply_style()

    def _build_ui(self):
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(PDFEditorWidget(), "📄  PDF 編輯器")
        self.tabs.addTab(PDFMergeWidget(),  "🔗  PDF 合併")
        self.tabs.addTab(BgRemoveWidget(),  "✂️   圖片去背")
        self.tabs.addTab(BatchConvertWidget(), "🖼️  批量轉檔")
        self.tabs.addTab(CompressWidget(),       "📦  檔案壓縮")
        self.tabs.addTab(VideoConvertWidget(),   "🎬  影片轉換")
        self.setCentralWidget(self.tabs)
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("就緒")

    def _apply_style(self):
        self.setStyleSheet("""
            QTabWidget::pane { border: 1px solid #ccc; }
            QTabBar::tab { padding: 8px 18px; font-size: 13px; }
            QTabBar::tab:selected { background: #fff; font-weight: bold; }
            QPushButton {
                padding: 6px 16px; border-radius: 5px;
                background: #2563eb; color: white; font-size: 13px;
            }
            QPushButton:hover { background: #1d4ed8; }
            QPushButton:disabled { background: #94a3b8; }
            QListWidget { border: 1px solid #ddd; border-radius: 4px; }
            QLabel#sectionTitle { font-size: 14px; font-weight: bold; color: #1e293b; }
        """)

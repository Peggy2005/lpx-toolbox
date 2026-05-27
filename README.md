# LPX 工具箱

桌面多功能檔案處理工具，基於 PyQt6 開發。

## 功能

| 功能 | 說明 |
|------|------|
| PDF 合併 | 拖曳 PDF 調整順序後合併，支援插入圖片頁 |
| 圖片去背 | 多模型 AI 去背（birefnet / isnet / u2net） |
| 批量圖片轉檔 | PNG / JPEG / WEBP / BMP / PDF，支援縮放與品質調整 |
| 檔案壓縮 | 圖片、PDF、PPTX / DOCX / XLSX 壓縮 |
| 影片轉換 | MOV ↔ MP4 ↔ GIF，內建 ffmpeg |

## 需求

- Python 3.10+
- macOS / Windows / Linux

## 安裝

```bash
bash install.sh
```

或手動：

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 啟動

```bash
bash run.sh
```

或：

```bash
source .venv/bin/activate
python src/main.py
```

## 依賴套件

| 套件 | 用途 |
|------|------|
| PyMuPDF | PDF 讀寫 |
| PyQt6 | GUI 框架 |
| Pillow | 圖片處理 |
| rembg | AI 去背 |
| onnxruntime | 去背模型推理 |
| imageio-ffmpeg | 影片轉換（內建 ffmpeg） |

> 首次使用去背功能時會自動下載模型（約 170 MB）。

## 輸出路徑

預設輸出至 `~/Desktop/lpx-agent/output`，可在各工具的「更改資料夾」按鈕調整。

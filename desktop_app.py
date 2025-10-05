import sys
import re
import requests
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QComboBox, QPushButton, QLineEdit, QLabel, QTextEdit, QMessageBox
)
from PySide6.QtCore import Qt, QThread, Signal, QObject, QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView
from maqasid_data import MAQASID_DATA

# --- Stylesheets (QSS) ---
LIGHT_STYLE = """
    QMainWindow, QWidget { background-color: #f0f0f0; color: #000; }
    QTextEdit, QLineEdit, QComboBox { background-color: #ffffff; color: #000; border: 1px solid #ccc; }
    QPushButton { background-color: #e1e1e1; border: 1px solid #adadad; padding: 5px; border-radius: 3px; }
    QPushButton:hover { background-color: #d1d1d1; }
    QLabel { color: #000; }
"""
DARK_STYLE = """
    QMainWindow, QWidget { background-color: #2b2b2b; color: #f0f0f0; }
    QTextEdit, QLineEdit, QComboBox { background-color: #3c3c3c; color: #f0f0f0; border: 1px solid #555; }
    QPushButton { background-color: #555; color: #f0f0f0; border: 1px solid #777; padding: 5px; border-radius: 3px; }
    QPushButton:hover { background-color: #666; }
    QLabel { color: #f0f0f0; }
"""

# --- PDF Viewer Window ---
class PDFViewerWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("عرض المصحف PDF")
        self.setGeometry(150, 150, 800, 900)
        self.web_view = QWebEngineView()
        self.setCentralWidget(self.web_view)
        # It's better to download the PDF locally for a desktop app,
        # but for simplicity, we will load from URL.
        self.web_view.load(QUrl("https://www.quran-pdf.com/arabic-quran.pdf"))

# --- Worker Threads ---
class QuranDataWorker(QObject):
    finished = Signal(object); error = Signal(str)
    def run(self):
        try:
            r = requests.get('https://api.alquran.cloud/v1/quran/quran-uthmani')
            r.raise_for_status()
            self.finished.emit(r.json())
        except requests.exceptions.RequestException as e: self.error.emit(f"Network Error: {e}")

class TafsirWorker(QObject):
    finished = Signal(int, object); error = Signal(str)
    def __init__(self, s_num): super().__init__(); self.s_num = s_num
    def run(self):
        try:
            r = requests.get(f"https://quranenc.com/api/v1/translation/sura/arabic_moyassar/{self.s_num}")
            r.raise_for_status()
            self.finished.emit(self.s_num, r.json())
        except requests.exceptions.RequestException as e: self.error.emit(f"Network Error: {e}")

# --- Main Application ---
class QuranApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("القرآن الكريم"); self.setGeometry(100, 100, 1200, 800)
        self.quran_data = None; self.tafsir_cache = {}
        self.current_view_mode = 'integrated'; self.current_surah_number = 1
        self.current_ayah_index = 0; self.is_dark_mode = False
        self.pdf_viewer = None
        self.setup_ui(); self.connect_signals()
        self.load_initial_data(); self.setStyleSheet(LIGHT_STYLE)

    def setup_ui(self):
        self.central_widget = QWidget(); self.setCentralWidget(self.central_widget)
        self.main_layout = QVBoxLayout(self.central_widget)

        # Top Controls
        self.top_controls_layout = QHBoxLayout()
        self.surah_select = QComboBox(); self.juz_select = QComboBox(); self.hizb_select = QComboBox()
        self.top_controls_layout.addWidget(QLabel("السورة:")); self.top_controls_layout.addWidget(self.surah_select)
        self.top_controls_layout.addWidget(QLabel("الجزء:")); self.top_controls_layout.addWidget(self.juz_select)
        self.top_controls_layout.addWidget(QLabel("الحزب:")); self.top_controls_layout.addWidget(self.hizb_select)
        self.top_controls_layout.addStretch()
        self.main_layout.addLayout(self.top_controls_layout)

        # Mid Controls
        self.mid_controls_layout = QHBoxLayout()
        self.search_input = QLineEdit(); self.search_input.setPlaceholderText("ابحث في القرآن...")
        self.search_button = QPushButton("بحث")
        self.integrated_view_btn = QPushButton("عرض متكامل")
        self.ayah_by_ayah_view_btn = QPushButton("عرض آية بآية")
        self.dark_mode_btn = QPushButton("وضع ليلي")
        self.pdf_view_btn = QPushButton("عرض PDF")
        self.mid_controls_layout.addWidget(self.search_input); self.mid_controls_layout.addWidget(self.search_button)
        self.mid_controls_layout.addStretch()
        self.mid_controls_layout.addWidget(self.integrated_view_btn); self.mid_controls_layout.addWidget(self.ayah_by_ayah_view_btn)
        self.mid_controls_layout.addWidget(self.pdf_view_btn); self.mid_controls_layout.addWidget(self.dark_mode_btn)
        self.main_layout.addLayout(self.mid_controls_layout)

        # Content Display
        self.content_display = QTextEdit(); self.content_display.setReadOnly(True)
        self.content_display.setLayoutDirection(Qt.RightToLeft)
        self.content_display.setStyleSheet("font-size: 20pt; text-align: right;")
        self.main_layout.addWidget(self.content_display)

        # Ayah Nav
        self.ayah_nav_widget = QWidget(); self.ayah_nav_layout = QHBoxLayout(self.ayah_nav_widget)
        self.prev_ayah_btn = QPushButton("الآية السابقة"); self.ayah_nav_label = QLabel("1 / 1")
        self.next_ayah_btn = QPushButton("الآية التالية")
        self.ayah_nav_layout.addWidget(self.prev_ayah_btn); self.ayah_nav_layout.addWidget(self.ayah_nav_label)
        self.ayah_nav_layout.addWidget(self.next_ayah_btn)
        self.main_layout.addWidget(self.ayah_nav_widget); self.ayah_nav_widget.setVisible(False)

        # Bottom Info
        self.bottom_info_box = QWidget(); self.bottom_layout = QVBoxLayout(self.bottom_info_box)
        self.maqsad_label = QLabel("مقصد السورة: "); self.maqsad_label.setWordWrap(True); self.maqsad_label.setAlignment(Qt.AlignRight)
        self.tafsir_label = QLabel("التفسير: "); self.tafsir_label.setWordWrap(True); self.tafsir_label.setAlignment(Qt.AlignRight)
        self.bottom_layout.addWidget(self.maqsad_label); self.bottom_layout.addWidget(self.tafsir_label)
        self.main_layout.addWidget(self.bottom_info_box)

    def connect_signals(self):
        self.surah_select.currentIndexChanged.connect(self.handle_surah_selection)
        self.integrated_view_btn.clicked.connect(lambda: self.set_view_mode('integrated'))
        self.ayah_by_ayah_view_btn.clicked.connect(lambda: self.set_view_mode('ayah-by-ayah'))
        self.prev_ayah_btn.clicked.connect(self.go_to_previous_ayah)
        self.next_ayah_btn.clicked.connect(self.go_to_next_ayah)
        self.search_button.clicked.connect(self.search_in_quran)
        self.dark_mode_btn.clicked.connect(self.toggle_dark_mode)
        self.pdf_view_btn.clicked.connect(self.open_pdf_viewer)

    def open_pdf_viewer(self):
        if not self.pdf_viewer:
            self.pdf_viewer = PDFViewerWindow(self)
        self.pdf_viewer.show()

    def toggle_dark_mode(self):
        self.is_dark_mode = not self.is_dark_mode
        self.setStyleSheet(DARK_STYLE if self.is_dark_mode else LIGHT_STYLE)
        self.dark_mode_btn.setText("وضع نهاري" if self.is_dark_mode else "وضع ليلي")

    def load_initial_data(self):
        self.content_display.setText("جارٍ تحميل بيانات القرآن...")
        self.thread = QThread(); self.worker = QuranDataWorker()
        self.worker.moveToThread(self.thread); self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.on_data_loaded); self.worker.error.connect(self.on_data_load_error)
        self.worker.finished.connect(self.thread.quit); self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater); self.thread.start()

    def on_data_loaded(self, data):
        self.quran_data = data.get('data')
        if not self.quran_data: self.on_data_load_error("Invalid Quran data format."); return
        self.populate_selectors(); self.handle_surah_selection()

    def on_data_load_error(self, error_message):
        QMessageBox.critical(self, "Data Load Error", error_message)

    def populate_selectors(self):
        for surah in self.quran_data['surahs']: self.surah_select.addItem(f"{surah['number']}. {surah['name']}", surah['number'])
        for i in range(1, 31): self.juz_select.addItem(f"الجزء {i}", i)
        for i in range(1, 61): self.hizb_select.addItem(f"الحزب {i}", i)

    def handle_surah_selection(self):
        self.current_surah_number = self.surah_select.currentData()
        self.current_ayah_index = 0
        self.display_content(); self.fetch_tafsir(self.current_surah_number)

    def set_view_mode(self, mode):
        self.current_view_mode = mode; self.display_content()

    def display_content(self):
        if not self.quran_data: return
        surah = self.quran_data['surahs'][self.current_surah_number - 1]
        maqsad_info = next((item for item in MAQASID_DATA if item["id"] == self.current_surah_number), None)
        self.maqsad_label.setText(f"<b>مقصد السورة:</b> {maqsad_info['maqsad'] if maqsad_info else 'N/A'}")

        is_integrated = self.current_view_mode == 'integrated'
        self.ayah_nav_widget.setVisible(not is_integrated)
        self.tafsir_label.setVisible(not is_integrated)
        if is_integrated:
            full_text = f"<h1 style='text-align: center;'>{surah['name']}</h1><br>"
            full_text += "".join([f"<p>{ayah['text']} ({ayah['numberInSurah']})</p>" for ayah in surah['ayahs']])
            self.content_display.setHtml(full_text)
        else: self.display_single_ayah()

    def display_single_ayah(self):
        surah = self.quran_data['surahs'][self.current_surah_number - 1]
        ayah = surah['ayahs'][self.current_ayah_index]
        self.content_display.setHtml(f"<h1 style='text-align: center;'>{surah['name']}</h1><br><p style='font-size: 24pt;'>{ayah['text']}</p>")
        self.ayah_nav_label.setText(f"{self.current_ayah_index + 1} / {len(surah['ayahs'])}")
        self.prev_ayah_btn.setEnabled(self.current_ayah_index > 0)
        self.next_ayah_btn.setEnabled(self.current_ayah_index < len(surah['ayahs']) - 1)

        tafsir_data = self.tafsir_cache.get(self.current_surah_number)
        if tafsir_data:
            ayah_tafsir = next((t for t in tafsir_data if t['aya'] == str(ayah['numberInSurah'])), None)
            self.tafsir_label.setText(f"<b>التفسير:</b> {ayah_tafsir['translation'] if ayah_tafsir else 'N/A'}")
        else: self.tafsir_label.setText("<b>التفسير:</b> جارٍ التحميل...")

    def go_to_previous_ayah(self):
        if self.current_ayah_index > 0: self.current_ayah_index -= 1; self.display_single_ayah()

    def go_to_next_ayah(self):
        surah = self.quran_data['surahs'][self.current_surah_number - 1]
        if self.current_ayah_index < len(surah['ayahs']) - 1: self.current_ayah_index += 1; self.display_single_ayah()

    def fetch_tafsir(self, surah_number):
        if surah_number in self.tafsir_cache: return
        self.tafsir_thread = QThread(); self.tafsir_worker = TafsirWorker(surah_number)
        self.tafsir_worker.moveToThread(self.tafsir_thread); self.tafsir_thread.started.connect(self.tafsir_worker.run)
        self.tafsir_worker.finished.connect(self.on_tafsir_loaded); self.tafsir_worker.error.connect(self.on_tafsir_load_error)
        self.tafsir_worker.finished.connect(self.tafsir_thread.quit); self.tafsir_worker.finished.connect(self.tafsir_worker.deleteLater)
        self.tafsir_thread.finished.connect(self.tafsir_thread.deleteLater); self.tafsir_thread.start()

    def on_tafsir_loaded(self, surah_number, data):
        tafsir_result = data.get('result')
        if tafsir_result:
            self.tafsir_cache[surah_number] = tafsir_result
            if self.current_surah_number == surah_number and self.current_view_mode == 'ayah-by-ayah': self.display_single_ayah()
        else: self.on_tafsir_load_error("Invalid Tafsir data format.")

    def on_tafsir_load_error(self, error_message): self.tafsir_label.setText(f"<b>التفسير:</b> {error_message}")

    def normalize_arabic(self, text): return re.sub(r'[\u064B-\u0652]', '', text)

    def search_in_quran(self):
        search_term = self.search_input.text().strip()
        if not search_term or not self.quran_data: return
        normalized_term = self.normalize_arabic(search_term); results = []
        for surah in self.quran_data['surahs']:
            for ayah in surah['ayahs']:
                if normalized_term in self.normalize_arabic(ayah['text']):
                    hl_text = ayah['text'].replace(search_term, f"<span style='background-color: yellow; color: black;'>{search_term}</span>")
                    results.append(f"<p>{hl_text} ({surah['name']}:{ayah['numberInSurah']})</p>")
        self.content_display.setHtml(f"<h2>نتائج البحث عن: '{search_term}'</h2>" + "".join(results) if results else f"<h2>No results for: '{search_term}'</h2>")
        self.ayah_nav_widget.setVisible(False); self.tafsir_label.setVisible(False)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    window = QuranApp()
    window.show()
    sys.exit(app.exec())
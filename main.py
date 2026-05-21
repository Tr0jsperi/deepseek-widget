import sys
import os
import requests
from dotenv import load_dotenv
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QPushButton, QHBoxLayout
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer

# ---------------- 异步请求线程 ----------------
class BalanceFetcherThread(QThread):
    """
    后台线程：处理网络请求，防止阻塞主 UI 线程
    """
    success_signal = pyqtSignal(str, str)  # 传递: (总余额, 货币单位)
    error_signal = pyqtSignal(str)         # 传递: 错误信息

    def __init__(self, api_key):
        super().__init__()
        self.api_key = api_key

    def run(self):
        url = "https://api.deepseek.com/user/balance"
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }
        
        try:
            # 这里的请求在子线程中运行，不会卡顿界面
            response = requests.get(url, headers=headers, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                if data.get("is_available") and "balance_infos" in data:
                    balance_info = data["balance_infos"][0] 
                    currency = balance_info.get("currency", "CNY")
                    total = balance_info.get("total_balance", "0.00")
                    self.success_signal.emit(total, currency)
                else:
                    self.error_signal.emit("数据格式异常")
            elif response.status_code == 401:
                self.error_signal.emit("API Key 错误或失效")
            else:
                self.error_signal.emit(f"HTTP 错误: {response.status_code}")
                
        except requests.exceptions.RequestException:
            self.error_signal.emit("网络请求超时或失败")

# ---------------- 主悬浮窗 UI ----------------
class DeepSeekWidget(QWidget):
    def __init__(self, api_key):
        super().__init__()
        self.api_key = api_key
        self.fetcher_thread = None
        
        self.init_ui()
        self.setup_timers()
        
        # 启动时立即获取一次
        self.fetch_balance()
        
    def init_ui(self):
        # 无边框、始终置顶、作为工具窗口隐藏独立图标 (macOS 适用)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | 
                            Qt.WindowType.WindowStaysOnTopHint | 
                            Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        # 样式表 (CSS)
        self.setStyleSheet("""
            QWidget {
                background-color: rgba(30, 33, 40, 240);
                color: #e0e0e0;
                border-radius: 12px;
                font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
            }
            QLabel#title {
                font-size: 15px;
                font-weight: bold;
                color: #ffffff;
            }
            QLabel#balance {
                font-size: 20px;
                font-weight: bold;
                color: #00e676; /* 深邃绿 */
            }
            QPushButton {
                background-color: rgba(255, 255, 255, 0.1);
                color: white;
                border: 1px solid rgba(255, 255, 255, 0.2);
                border-radius: 6px;
                padding: 5px 10px;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.2);
            }
            QPushButton:pressed {
                background-color: rgba(255, 255, 255, 0.05);
            }
            QPushButton#closeBtn:hover {
                background-color: rgba(244, 67, 54, 0.8);
                border: 1px solid rgba(244, 67, 54, 1);
            }
        """)
        
        layout = QVBoxLayout()
        layout.setContentsMargins(15, 15, 15, 15)
        
        self.title_label = QLabel("DeepSeek 余额")
        self.title_label.setObjectName("title")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.balance_label = QLabel("正在加载...")
        self.balance_label.setObjectName("balance")
        self.balance_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        btn_layout = QHBoxLayout()
        
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.fetch_balance)
        
        self.close_btn = QPushButton("关闭")
        self.close_btn.setObjectName("closeBtn")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        
        btn_layout.addWidget(self.refresh_btn)
        btn_layout.addWidget(self.close_btn)
        
        layout.addWidget(self.title_label)
        layout.addSpacing(5)
        layout.addWidget(self.balance_label)
        layout.addSpacing(5)
        layout.addLayout(btn_layout)
        
        self.setLayout(layout)
        self.resize(240, 130)
        self.old_pos = None

    def setup_timers(self):
        # 建立定时器，每 5 秒 (5000 毫秒) 自动刷新一次
        self.auto_refresh_timer = QTimer(self)
        self.auto_refresh_timer.timeout.connect(self.fetch_balance)
        self.auto_refresh_timer.start(5000)

    def fetch_balance(self):
        # 防止重复点击生成多个线程
        if self.fetcher_thread and self.fetcher_thread.isRunning():
            return
            
        self.balance_label.setText("同步中...")
        self.balance_label.setStyleSheet("color: #64b5f6;") # 刷新时变为蓝色
        
        self.fetcher_thread = BalanceFetcherThread(self.api_key)
        self.fetcher_thread.success_signal.connect(self.on_fetch_success)
        self.fetcher_thread.error_signal.connect(self.on_fetch_error)
        self.fetcher_thread.start()

    def on_fetch_success(self, total, currency):
        self.balance_label.setText(f"{total} {currency}")
        self.balance_label.setStyleSheet("color: #00e676;") # 成功恢复绿色

    def on_fetch_error(self, error_msg):
        self.balance_label.setText(error_msg)
        self.balance_label.setStyleSheet("color: #ff5252;") # 失败变为红色

    # ---------------- 鼠标事件：实现无边框窗口拖拽 ----------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.old_pos = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        if self.old_pos is not None:
            delta = event.globalPosition().toPoint() - self.old_pos
            self.move(self.pos() + delta)
            self.old_pos = event.globalPosition().toPoint()

    def mouseReleaseEvent(self, event):
        self.old_pos = None

if __name__ == '__main__':
    # 加载 .env 文件中的环境变量
    load_dotenv()
    
    API_KEY = os.getenv("DEEPSEEK_API_KEY")
    
    app = QApplication(sys.argv)
    
    if not API_KEY:
        print("错误: 未在 .env 文件中找到 DEEPSEEK_API_KEY，请检查配置。")
        sys.exit(1)
        
    widget = DeepSeekWidget(API_KEY)
    widget.show()
    sys.exit(app.exec())

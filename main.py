import tkinter as tk
from tkinter import filedialog
from PIL import Image, ImageTk, ImageSequence
import cv2
import threading
import numpy as np  # 必須安裝: pip install numpy

class WatermarkInstance(tk.Toplevel):
    def __init__(self, master, file_path):
        super().__init__(master)
        self.file_path = file_path
        self.withdraw()
        
        # 核心數據
        self.data_lock = threading.Lock()
        self.raw_pil_frames = []   # 儲存原始 RGBA PIL 圖片
        self.frames = []           # 儲存縮放後的 PhotoImage
        self.frame_durations = []  
        self.frame_index = 0
        self.current_scale = 1.0
        self.bg_color = '#010101'
        
        # 視窗屬性
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.config(bg=self.bg_color)
        self.attributes("-transparentcolor", self.bg_color)

        self.label = tk.Label(self, bg=self.bg_color, bd=0)
        self.label.pack()

        # 事件綁定
        self.label.bind("<Button-1>", self.start_move)
        self.label.bind("<B1-Motion>", self.do_move)
        self.label.bind("<Button-3>", self.show_menu)
        
        self.create_menu()

        # 啟動背景載入
        threading.Thread(target=self.load_media_task, daemon=True).start()

    def load_media_task(self):
        temp_pil_frames = []
        temp_durations = []
        try:
            if self.file_path.lower().endswith('.gif'):
                with Image.open(self.file_path) as img:
                    for frame in ImageSequence.Iterator(img):
                        d = frame.info.get('duration', 100)
                        if d < 20: 
                            d = 100 
                        temp_durations.append(d)
                        # 強制轉為 RGBA 格式
                        f = frame.copy().convert("RGBA")
                        if f.width > 800:
                            f = f.resize((800, int(f.height * (800/f.width))), Image.Resampling.BILINEAR)
                        temp_pil_frames.append(f)
            else:
                cap = cv2.VideoCapture(self.file_path)
                fps = cap.get(cv2.CAP_PROP_FPS)
                v_delay = int(1000 / fps) if fps > 0 else 33
                while True:
                    ret, frame = cap.read()
                    if not ret: 
                        break
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGBA)
                    temp_pil_frames.append(Image.fromarray(frame_rgb))
                    temp_durations.append(v_delay)
                cap.release()

            with self.data_lock:
                self.raw_pil_frames = temp_pil_frames
                self.frame_durations = temp_durations
                self._apply_scale(1.0)

            self.after(0, self.ready_to_show)
        except Exception as e:
            print(f"Error loading: {e}")
            self.destroy()

    # --- 核心：去背功能 (確保這段在 class 內部) ---
    def process_remove_bg(self, mode="black"):
        """ 去背核心邏輯 """
        with self.data_lock:
            if not self.raw_pil_frames:
                return
            
            new_raw_frames = []
            for img in self.raw_pil_frames:
                data = np.array(img)
                # 分離通道 (R, G, B)
                r, g, b = data[:,:,0], data[:,:,1], data[:,:,2]

                if mode == "black":
                    # 顏色值低於 30 的判定為黑色
                    mask = (r < 30) & (g < 30) & (b < 30)
                elif mode == "white":
                    # 顏色值高於 220 的判定為白色
                    mask = (r > 220) & (g > 220) & (b > 220)
                elif mode == "auto":
                    # 抓左上角像素顏色作為基準
                    bg_ref = data[0, 0, :3]
                    mask = np.all(np.abs(data[:, :, :3] - bg_ref) < 30, axis=2)
                else:
                    continue

                # 將遮罩區域的 Alpha 通道 (index 3) 設為 0
                data[mask, 3] = 0
                new_raw_frames.append(Image.fromarray(data))
            
            self.raw_pil_frames = new_raw_frames
            self._apply_scale(self.current_scale)

    def _apply_scale(self, scale):
        self.frames = []
        for img in self.raw_pil_frames:
            w, h = img.size
            resized = img.resize((int(w*scale), int(h*scale)), Image.Resampling.BILINEAR)
            self.frames.append(ImageTk.PhotoImage(resized))

    def ready_to_show(self):
        if not self.frames: 
            return
        w, h = self.frames[0].width(), self.frames[0].height()
        self.geometry(f"{w}x{h}+200+200")
        self.deiconify()
        self.animate()

    def animate(self):
        try:
            with self.data_lock:
                if self.frames:
                    self.frame_index = (self.frame_index + 1) % len(self.frames)
                    self.label.config(image=self.frames[self.frame_index])
                    delay = self.frame_durations[self.frame_index]
            self.after(delay, self.animate)
        except Exception:
            pass

    def create_menu(self):
        self.menu = tk.Menu(self, tearoff=0)
        
        # 調整大小
        size_menu = tk.Menu(self.menu, tearoff=0)
        for s in [0.25, 0.5, 0.75, 1.0, 1.5, 2.0]:
            size_menu.add_command(label=f"{int(s*100)}%", command=lambda val=s: self.change_size(val))
        self.menu.add_cascade(label="調整大小", menu=size_menu)

        # 去背選單
        bg_menu = tk.Menu(self.menu, tearoff=0)
        bg_menu.add_command(label="移除黑色背景", command=lambda: self.process_remove_bg("black"))
        bg_menu.add_command(label="移除白色背景", command=lambda: self.process_remove_bg("white"))
        bg_menu.add_command(label="自動偵測去背 (左上角顏色)", command=lambda: self.process_remove_bg("auto"))
        self.menu.add_cascade(label="去背功能", menu=bg_menu)

        self.menu.add_separator()
        self.menu.add_command(label="關閉此浮水印", command=self.destroy)

    def change_size(self, scale):
        with self.data_lock:
            self.current_scale = scale
            self._apply_scale(scale)
        w, h = self.frames[0].width(), self.frames[0].height()
        self.geometry(f"{w}x{h}")

    def start_move(self, event):
        self.x, self.y = event.x, event.y

    def do_move(self, event):
        nx = self.winfo_x() + (event.x - self.x)
        ny = self.winfo_y() + (event.y - self.y)
        self.geometry(f"+{nx}+{ny}")

    def show_menu(self, event):
        self.menu.post(event.x_root, event.y_root)

class MainLauncher:
    def __init__(self, root):
        self.root = root
        self.root.title("動態浮水印控制台")
        self.root.geometry("300x180")
        tk.Label(root, text="🚀 多重浮水印管理", font=("Arial", 12, "bold")).pack(pady=10)
        tk.Button(root, text="+ 新增媒體 (GIF/MOV/MP4)", 
                  command=self.add_watermark, width=25, bg="#E3F2FD").pack(pady=10)

    def add_watermark(self):
        path = filedialog.askopenfilename(filetypes=[("媒體檔案", "*.gif *.mp4 *.mov *.avi *.mkv")])
        if path:
            WatermarkInstance(self.root, path)

if __name__ == "__main__":
    root = tk.Tk()
    app = MainLauncher(root)
    root.mainloop()
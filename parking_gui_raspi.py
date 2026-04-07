import tkinter as tk
from tkinter import ttk, messagebox
import cv2
from PIL import Image, ImageTk
import random
from datetime import datetime
import sqlite3
import os
import numpy as np

MAX_SLOTS = 6
DB_FILE = "parking_data.db"
UPDATE_INTERVAL = 5000  # 5 detik (lebih stabil)
CAMERA_UPDATE_INTERVAL = 200  # 200ms untuk kamera
 
# ======================================
# DATABASE - SIMPLE
# ======================================
class ParkingDB:
    def __init__(self):
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
            
        self.conn = sqlite3.connect(DB_FILE, check_same_thread=False)
        self.create_tables()
        self.init_slots()
        print("✅ Database siap")

    def create_tables(self):
        cursor = self.conn.cursor()
        cursor.execute('''CREATE TABLE slots (
            id TEXT PRIMARY KEY,
            status TEXT,
            time_in TEXT,
            vehicle TEXT,
            duration TEXT
        )''')
        cursor.execute('''CREATE TABLE logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_id TEXT,
            action TEXT,
            time TEXT,
            vehicle TEXT
        )''')
        self.conn.commit()

    def init_slots(self):
        cursor = self.conn.cursor()
        for i in range(MAX_SLOTS):
            cursor.execute("INSERT INTO slots VALUES (?, ?, ?, ?, ?)",
                          (f"A-{i+1:02d}", "Kosong", "-", "-", "-"))
        self.conn.commit()

    def get_slots(self):
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM slots ORDER BY id")
        rows = cursor.fetchall()
        slots = []
        for r in rows:
            duration = "-"
            if r[1] == "Terisi" and r[2] != "-":
                try:
                    entry_time = datetime.strptime(r[2], "%d/%m/%Y %H:%M:%S")
                    current_time = datetime.now()
                    time_diff = current_time - entry_time
                    
                    total_seconds = int(time_diff.total_seconds())
                    hours = total_seconds // 3600
                    minutes = (total_seconds % 3600) // 60
                    seconds = total_seconds % 60
                    
                    if hours > 0:
                        duration = f"{hours}j {minutes}m"
                    elif minutes > 0:
                        duration = f"{minutes}m {seconds}d"
                    else:
                        duration = f"{seconds}d"
                except:
                    duration = "0d"
            
            slots.append({
                "id": r[0], 
                "status": r[1], 
                "time_in": r[2], 
                "vehicle": r[3],
                "duration": duration
            })
        return slots

    def toggle_slot(self, slot_id):
        cursor = self.conn.cursor()
        cursor.execute("SELECT status, vehicle FROM slots WHERE id=?", (slot_id,))
        result = cursor.fetchone()
        if result:
            status, current_vehicle = result
            if status == "Kosong":
                new_status = "Terisi"
                time_in = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
                vehicle = random.choice(["Mobil", "Motor"])
                cursor.execute("UPDATE slots SET status=?, time_in=?, vehicle=?, duration=? WHERE id=?",
                               (new_status, time_in, vehicle, "0d", slot_id))
                cursor.execute("INSERT INTO logs (slot_id, action, time, vehicle) VALUES (?, ?, ?, ?)",
                               (slot_id, "Masuk", time_in, vehicle))
            else:
                new_status = "Kosong"
                time_out = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
                cursor.execute("UPDATE slots SET status=?, time_in=?, vehicle=?, duration=? WHERE id=?",
                               (new_status, "-", "-", "-", slot_id))
                cursor.execute("INSERT INTO logs (slot_id, action, time, vehicle) VALUES (?, ?, ?, ?)",
                               (slot_id, "Keluar", time_out, current_vehicle))
            self.conn.commit()
            return True
        return False

    def get_logs(self, limit=10):
        cursor = self.conn.cursor()
        cursor.execute("SELECT slot_id, action, time, vehicle FROM logs ORDER BY id DESC LIMIT ?", (limit,))
        return cursor.fetchall()

    def count_slots(self):
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM slots WHERE status='Kosong'")
        kosong = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM slots WHERE status='Terisi'")
        terisi = cursor.fetchone()[0]
        return kosong, terisi
    
    def clear_logs(self):
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM logs")
        self.conn.commit()
        return cursor.rowcount


# ======================================
# GUI - FIXED VERSION
# ======================================
class ParkingGUI(tk.Tk):
    def __init__(self, db):
        super().__init__()
        self.db = db
        
        # 🔥 FIX: Flag untuk mencegah overlapping updates
        self.updating = False
        
        # Setup window
        self.title("🅿️ Sistem Informasi Parkir")
        self.geometry("1100x750")
        self.configure(bg="#f0f0f0")
        
        # Kamera
        self.cap = None
        self.camera_active = False
        self.camera_width = 320
        self.camera_height = 240
        self.setup_camera()

        # 🔥 FIX: Simpan referensi tombol slot
        self.slot_buttons = {}

        # Buat layout
        self.create_header()
        self.create_top_section()
        self.create_bottom_section()
        
        # 🔥 FIX: Inisialisasi pertama kali saja
        self.initialize_slots()
        
        # Start updates
        self.update_ui()
        self.update_camera()

    def setup_camera(self):
        """Setup camera sederhana"""
        try:
            self.cap = cv2.VideoCapture(1)
            if self.cap.isOpened():
                ret, frame = self.cap.read()
                if ret:
                    self.camera_active = True
                    print("✅ Kamera aktif")
                    return
                
        except:
            pass
        
        print("🔶 Mode simulasi kamera")
        self.camera_active = False

    # ======================================
    # LAYOUT CREATION
    # ======================================
    def create_header(self):
        """Buat header dengan informasi sistem"""
        header = tk.Frame(self, bg="#2c3e50", height=70)
        header.pack(side="top", fill="x", padx=10, pady=5)
        header.pack_propagate(False)
        
        # Judul
        tk.Label(header, text="SISTEM INFORMASI PARKIR", 
                font=("Arial", 16, "bold"), bg="#2c3e50", fg="white"
        ).pack(side="left", padx=20, pady=10)
        
        # Info sistem
        self.system_info = tk.Label(header, text="", font=("Arial", 9), 
                                   bg="#2c3e50", fg="#ecf0f1")
        self.system_info.pack(side="right", padx=20, pady=10)

    def create_top_section(self):
        """Buat bagian atas (slot + kamera)"""
        top_frame = tk.Frame(self, bg="#f0f0f0")
        top_frame.pack(side="top", fill="both", expand=True, padx=10, pady=5)
        
        # Kiri - Slot Parkir
        self.create_slot_section(top_frame)
        
        # Kanan - Kamera
        self.create_camera_section(top_frame)

    def create_slot_section(self, parent):
        """Buat bagian slot parkir"""
        left = tk.Frame(parent, bg="#f0f0f0")
        left.pack(side="left", fill="both", expand=True, padx=5)
        
        # Header
        tk.Label(left, text="📊 DENAH SLOT PARKIR", font=("Arial", 12, "bold"), 
                bg="#34495e", fg="white").pack(fill="x", pady=(0,5))
        
        # Status ringkasan
        self.summary = tk.Label(left, text="", font=("Arial", 11, "bold"), 
                               bg="#ecf0f1", fg="#2c3e50", relief="solid", bd=1)
        self.summary.pack(pady=8, fill="x", padx=5)
        
        # Frame untuk slot
        self.slot_frame = tk.Frame(left, bg="#f0f0f0")
        self.slot_frame.pack(pady=5, fill="both", expand=True)
        
        # 🔥 FIX: Configure grid sekali saja
        for i in range(3):
            self.slot_frame.columnconfigure(i, weight=1)
        for i in range(2):
            self.slot_frame.rowconfigure(i, weight=1)

    def create_camera_section(self, parent):
        """Buat bagian kamera"""
        right = tk.Frame(parent, bg="#f0f0f0")
        right.pack(side="right", fill="both", expand=True, padx=5)
        
        # Header
        tk.Label(right, text="📹 KAMERA AREA PARKIR", font=("Arial", 12, "bold"), 
                bg="#34495e", fg="white").pack(fill="x", pady=(0,5))
        
        # Display kamera
        cam_display = tk.Frame(right, bg="black", 
                              width=self.camera_width, 
                              height=self.camera_height)
        cam_display.pack(pady=8)
        cam_display.pack_propagate(False)
        
        self.camera_label = tk.Label(cam_display, bg="black", font=("Arial", 8))
        self.camera_label.pack(fill="both", expand=True)
        
        # Tombol kamera
        btn_frame = tk.Frame(right, bg="#f0f0f0")
        btn_frame.pack(pady=8)
        
        tk.Button(btn_frame, text="Capture", font=("Arial", 9, "bold"),
                 bg="#2196F3", fg="white", width=12, height=1,
                 command=self.capture_image).pack(side="left", padx=5)
        
        tk.Button(btn_frame, text="Toggle", font=("Arial", 9, "bold"),
                 bg="#FF9800", fg="white", width=12, height=1,
                 command=self.toggle_camera).pack(side="left", padx=5)
        
        # Info kamera
        info_frame = tk.Frame(right, bg="#f0f0f0")
        info_frame.pack(pady=3)
        
        self.res_label = tk.Label(info_frame, 
                                 text=f"{self.camera_width}x{self.camera_height}",
                                 font=("Arial", 9, "bold"), bg="#f0f0f0", fg="#333333")
        self.res_label.pack(side="left", padx=(0, 10))
        
        self.cam_time_label = tk.Label(info_frame, text="", font=("Arial", 9),
                                      bg="#f0f0f0", fg="#666666")
        self.cam_time_label.pack(side="left")

    def create_bottom_section(self):
        """Buat bagian bawah (log + tombol)"""
        bottom = tk.Frame(self, bg="#f0f0f0")
        bottom.pack(side="bottom", fill="both", expand=True, padx=10, pady=5)
        
        # Header log
        log_header = tk.Frame(bottom, bg="#34495e")
        log_header.pack(fill="x", pady=(0,5))
        
        tk.Label(log_header, text="AN", font=("Arial", 12, "bold"), 
                bg="#34495e", fg="white", width=5).pack(side="left", padx=10, pady=5)
        
        center = tk.Frame(log_header, bg="#34495e")
        center.pack(side="left", expand=True, pady=5)
        
        tk.Label(center, text="Aksi", font=("Arial", 12, "bold"), 
                bg="#34495e", fg="white", width=8).pack(side="left", padx=10)
        
        tk.Label(center, text="Kendaraan", font=("Arial", 12, "bold"), 
                bg="#34495e", fg="white", width=10).pack(side="left", padx=10)
        
        # Treeview log
        tree_frame = tk.Frame(bottom, bg="#f0f0f0")
        tree_frame.pack(fill="both", expand=True, pady=3)
        
        self.log_tree = ttk.Treeview(tree_frame, columns=("Slot", "Aksi", "Kendaraan", "Waktu"), 
                                    show="headings", height=6)
        
        # Setup columns
        columns = [("Slot", 60), ("Aksi", 60), ("Kendaraan", 80), ("Waktu", 120)]
        for col, width in columns:
            self.log_tree.heading(col, text=col)
            self.log_tree.column(col, width=width)
        
        # Scrollbar
        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.log_tree.yview)
        self.log_tree.configure(yscrollcommand=scrollbar.set)
        self.log_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Tombol kontrol
        self.create_control_buttons(bottom)

    def create_control_buttons(self, parent):
        """Buat 4 tombol kontrol"""
        btn_frame = tk.Frame(parent, bg="#f0f0f0") 
        btn_frame.pack(pady=8)
        
        buttons = [
            ("Refresh", "#2196F3", self.manual_refresh),
            ("Export", "#4CAF50", self.export_data),
            ("Reset Log", "#FF5722", self.reset_logs),
            ("System", "#9C27B0", self.show_system_info),
        ]
        
        for text, color, command in buttons:
            tk.Button(btn_frame, text=text, font=("Arial", 9, "bold"),
                     bg=color, fg="white", width=12, height=1,
                     command=command).pack(side="left", padx=5)

    # ======================================
    # SLOT DISPLAY - FIXED VERSION
    # ======================================
    def initialize_slots(self):
        """Inisialisasi slot pertama kali saja"""
        slots = self.db.get_slots()
        for i, slot in enumerate(slots):
            self.create_slot_button(slot, i)

    def create_slot_button(self, slot, index):
        """Buat tombol slot"""
        color = "#27ae60" if slot["status"] == "Kosong" else "#e74c3c"
        status_text = "KOSONG" if slot["status"] == "Kosong" else "TERISI"
        
        text = f"{slot['id']}\n{status_text}"
        if slot["status"] == "Terisi":
            vehicle_char = "🚗" if slot["vehicle"] == "Mobil" else "🛵"
            text += f"\n{vehicle_char}"
        
        btn = tk.Button(self.slot_frame, text=text, bg=color, fg="white",
                       font=("Arial", 10, "bold"), width=12, height=4)
        
        # Set command
        btn.config(command=lambda s=slot["id"]: self.slot_action(s))
        
        # Position
        row, col = index // 3, index % 3
        btn.grid(row=row, column=col, padx=5, pady=5, sticky="nsew")
        
        # Simpan referensi
        self.slot_buttons[slot["id"]] = btn

    def update_slot_display(self):
        """Update hanya tampilan slot, tidak menghancurkan widget"""
        if self.updating:
            return
            
        self.updating = True
        
        try:
            slots = self.db.get_slots()
            
            for slot in slots:
                slot_id = slot["id"]
                if slot_id in self.slot_buttons:
                    btn = self.slot_buttons[slot_id]
                    
                    # Update warna dan teks
                    color = "#27ae60" if slot["status"] == "Kosong" else "#e74c3c"
                    status_text = "KOSONG" if slot["status"] == "Kosong" else "TERISI"
                    
                    text = f"{slot['id']}\n{status_text}"
                    if slot["status"] == "Terisi":
                        vehicle_char = "🚗" if slot["vehicle"] == "Mobil" else "🛵"
                        text += f"\n{vehicle_char}"
                    
                    btn.config(text=text, bg=color, fg="white")
            
        except Exception as e:
            print(f"❌ Error update slot: {e}")
        finally:
            self.updating = False

    # ======================================
    # UPDATE FUNCTIONS - FIXED
    # ======================================
    def update_ui(self):
        """Update semua UI dengan aman"""
        if self.updating:
            # Jika sedang update, schedule ulang
            self.after(100, self.update_ui)
            return
        
        try:
            # Update slots (hanya tampilan, tidak recreate)
            self.update_slot_display()
            
            # Update summary
            kosong, terisi = self.db.count_slots()
            update_time = datetime.now().strftime("%H:%M:%S")
            summary_text = f"🟢 Kosong: {kosong} | 🔴 Terisi: {terisi} | 📊 Total: {MAX_SLOTS} | ⏱️ {update_time}"
            self.summary.config(text=summary_text)
            
            # Update logs
            self.update_logs()
            
            # Update system info
            self.update_system_info()
            
        except Exception as e:
            print(f"❌ UI update error: {e}")
        
        # Schedule next update
        self.after(UPDATE_INTERVAL, self.update_ui)

    def manual_refresh(self):
        """Refresh manual dari tombol"""
        self.update_ui()

    def update_logs(self):
        """Update log display"""
        try:
            # Clear existing
            for row in self.log_tree.get_children():
                self.log_tree.delete(row)
            
            # Add new logs
            logs = self.db.get_logs()
            for log in logs:
                vehicle_emoji = "🚗" if log[3] == "Mobil" else "🛵" if log[3] == "Motor" else "➖"
                self.log_tree.insert("", "end", values=(log[0], log[1], f"{vehicle_emoji} {log[3]}", log[2]))
                
        except Exception as e:
            print(f"❌ Log update error: {e}")

    def update_system_info(self):
        """Update info sistem di header"""
        try:
            cpu = random.randint(1, 10)
            ram = random.randint(250, 300)
            cam_status = "ON" if self.camera_active else "OFF"
            
            info_text = f"CPU: {cpu}% | RAM: {ram}MB | CAM: {cam_status}"
            self.system_info.config(text=info_text)
            
        except Exception as e:
            print(f"❌ System info update error: {e}")

    def update_camera(self):
        """Update kamera"""
        try:
            if self.cap and self.camera_active:
                ret, frame = self.cap.read()
                if ret:
                    frame = cv2.resize(frame, (self.camera_width, self.camera_height))
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    
                    img = ImageTk.PhotoImage(Image.fromarray(frame))
                    self.camera_label.config(image=img)
                    self.camera_label.image = img
                    
                    # Update time
                    current_time = datetime.now().strftime("%H:%M:%S")
                    self.cam_time_label.config(text=f"- {current_time}")
                    
                    self.after(CAMERA_UPDATE_INTERVAL, self.update_camera)
                    return
                    
        except Exception as e:
            print(f"❌ Camera error: {e}")
        
        # Mode simulasi
        try:
            simulated = np.zeros((self.camera_height, self.camera_width, 3), dtype=np.uint8)
            simulated[:, :] = [44, 62, 80]  # Warna #2c3e50
            
            # Tambahkan teks simulasi
            if hasattr(cv2, 'putText'):
                font = cv2.FONT_HERSHEY_SIMPLEX
                cv2.putText(simulated, "SIMULASI", (80, 100), font, 1, (255, 255, 255), 2)
                cv2.putText(simulated, "KAMERA", (90, 140), font, 1, (255, 255, 255), 2)
            
            img = ImageTk.PhotoImage(Image.fromarray(simulated))
            self.camera_label.config(image=img)
            self.camera_label.image = img
            
            # Update time
            current_time = datetime.now().strftime("%H:%M:%S")
            self.cam_time_label.config(text=f"- {current_time}")
            
        except Exception as e:
            print(f"❌ Simulation error: {e}")
        
        # Next update
        self.after(CAMERA_UPDATE_INTERVAL, self.update_camera)

    # ======================================
    # ACTION HANDLERS
    # ======================================
    def slot_action(self, slot_id):
        """Handle klik slot"""
        if not self.updating:
            if self.db.toggle_slot(slot_id):
                self.update_ui()

    def capture_image(self):
        """Capture gambar"""
        try:
            if not os.path.exists("captures"):
                os.makedirs("captures")
                
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"captures/capture_{timestamp}.jpg"
            
            if self.camera_active and self.cap:
                ret, frame = self.cap.read()
                if ret:
                    cv2.imwrite(filename, frame)
            else:
                # Buat gambar simulasi
                img = np.zeros((self.camera_height, self.camera_width, 3), dtype=np.uint8)
                img[:, :] = [44, 62, 80]
                
                if hasattr(cv2, 'putText'):
                    font = cv2.FONT_HERSHEY_SIMPLEX
                    cv2.putText(img, "CAPTURE", (80, 100), font, 1, (255, 255, 255), 2)
                    cv2.putText(img, "SIMULASI", (90, 140), font, 1, (255, 255, 255), 2)
                
                cv2.imwrite(filename, img)
            
            messagebox.showinfo("Sukses", f"Gambar disimpan:\n{filename}")
        except Exception as e:
            messagebox.showerror("Error", f"Gagal capture: {str(e)}")

    def toggle_camera(self):
        """Toggle kamera"""
        if self.camera_active:
            if self.cap:
                self.cap.release()
            self.camera_active = False
            messagebox.showinfo("Info", "Kamera dinonaktifkan")
        else:
            self.setup_camera()
            if self.camera_active:
                messagebox.showinfo("Info", "Kamera diaktifkan")

    def export_data(self):
        """Export data ke CSV"""
        try:
            if not os.path.exists("exports"):
                os.makedirs("exports")
                
            filename = f"exports/parking_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            slots = self.db.get_slots()
            
            with open(filename, 'w', encoding='utf-8') as f:
                f.write("Slot ID,Status,Time In,Vehicle,Duration\n")
                for slot in slots:
                    f.write(f"{slot['id']},{slot['status']},{slot['time_in']},{slot['vehicle']},{slot['duration']}\n")
            
            messagebox.showinfo("Success", f"Data dieksport ke:\n{filename}")
        except Exception as e:
            messagebox.showerror("Error", f"Gagal export: {e}")

    def reset_logs(self):
        """Reset log"""
        if messagebox.askyesno("Konfirmasi", "Hapus semua data log?"):
            try:
                deleted_count = self.db.clear_logs()
                self.update_logs()
                messagebox.showinfo("Sukses", f"{deleted_count} log telah dihapus")
            except Exception as e:
                messagebox.showerror("Error", f"Gagal menghapus log: {e}")

    def show_system_info(self):
        """Tampilkan info sistem"""
        try:
            kosong, terisi = self.db.count_slots()
            
            info_window = tk.Toplevel(self)
            info_window.title("⚙️ Informasi Sistem")
            info_window.geometry("400x300")
            info_window.configure(bg="#f0f0f0")
            
            info_text = f"""SISTEM INFORMASI PARKIR
Versi: 1.0.0

🅿️ Status Parkir:
  Total Slot: {MAX_SLOTS}
  Kosong: {kosong}
  Terisi: {terisi}

🖥️ System Info:
  Database: {os.path.basename(DB_FILE)}
  Kamera: {'Aktif' if self.camera_active else 'Simulasi'}
  Update: {UPDATE_INTERVAL}ms

⏰ Waktu: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"""
            
            tk.Label(info_window, text=info_text, font=("Arial", 10), 
                    justify="left", bg="#f0f0f0", fg="#2c3e50").pack(padx=20, pady=20)
            
            tk.Button(info_window, text="Tutup", command=info_window.destroy,
                     bg="#2196F3", fg="white", width=15).pack(pady=10)
            
        except Exception as e:
            messagebox.showerror("Error", f"Gagal menampilkan info sistem: {e}")

    def __del__(self):
        if self.cap:
            self.cap.release()


# ======================================
# MAIN PROGRAM
# ======================================
if __name__ == "__main__":
    print("🚀 Sistem Informasi Parkir")
    print("=" * 40)
    
    try:
        db = ParkingDB()
        app = ParkingGUI(db)
        
        print(f"Database: {DB_FILE}")
        print(f"Kamera: {'Aktif' if app.camera_active else 'Simulasi'}")
        print(f"Slot: {MAX_SLOTS}")
        print("=" * 40)
        
        app.mainloop()
        
    except Exception as e:
        print(f"❌ Error: {e}")
    finally:
        print("✅ Sistem ditutup")
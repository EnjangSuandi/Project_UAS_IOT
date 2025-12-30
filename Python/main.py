import cv2
import serial
import time
import os
import sqlite3
import numpy as np

# --- KONFIGURASI ---
PORT_COM = 'COM5' 
BAUD_RATE = 115200
MASTER_PATH = "master_produk"
SAVE_PATH = "hasil_deteksi"
DB_NAME = 'inventaris_produk.db'

# Pastikan folder ada
for path in [MASTER_PATH, SAVE_PATH]:
    if not os.path.exists(path): os.makedirs(path)

# Inisialisasi Database (Hapus file .db manual jika sebelumnya error kolom)
conn = sqlite3.connect(DB_NAME)
cursor = conn.cursor()
cursor.execute('''CREATE TABLE IF NOT EXISTS deteksi 
                  (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                   waktu TEXT, 
                   nama_barang TEXT, 
                   suhu TEXT, 
                   total_ke INTEGER, 
                   path_foto TEXT)''')
conn.commit()

# Fungsi Hitung Total Barang dari Database
def get_total_barang(nama):
    cursor.execute("SELECT COUNT(*) FROM deteksi WHERE nama_barang = ?", (nama,))
    result = cursor.fetchone()
    return result[0] + 1 

# Fungsi Pencocokan Gambar (ORB Algorithm)
def identifikasi_benda(frame_sekarang):
    orb = cv2.ORB_create()
    kp2, des2 = orb.detectAndCompute(frame_sekarang, None)
    if des2 is None: return "None", 0

    best_match = "None"
    max_score = 0

    for file in os.listdir(MASTER_PATH):
        img_master = cv2.imread(os.path.join(MASTER_PATH, file), 0)
        if img_master is None: continue
        kp1, des1 = orb.detectAndCompute(img_master, None)
        
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        try:
            matches = bf.match(des1, des2)
            score = len(matches)
            if score > max_score:
                max_score = score
                best_match = os.path.splitext(file)[0]
        except: continue
    return best_match, max_score

# Koneksi Serial & Kamera
try:
    ser = serial.Serial(PORT_COM, BAUD_RATE, timeout=0.1)
    time.sleep(2)
except: ser = None

cap = cv2.VideoCapture(0)
latest_data = "Data Sensor..."
display_msg = "Mencari Objek..."

# --- VARIABEL LOGIKA KUNCI & COUNTER ---
is_locked = False 
last_seen_time = 0
THRESHOLD_SKOR = 50 # Sesuaikan sensitivitas (30-60)

while True:
    ret, frame = cap.read()
    if not ret: break
    display_frame = cv2.flip(frame, 1) # Mirroring untuk tampilan

    # 1. Identifikasi Objek Secara Visual
    nama_terdeteksi, skor = identifikasi_benda(frame)

    # 2. Baca Data Serial (Hanya untuk Suhu/Getaran)
    val_suhu = "N/A"
    if ser and ser.in_waiting > 0:
        try:
            line = ser.readline().decode('utf-8', errors='ignore').strip()
            if "Suhu" in line:
                latest_data = line
                val_suhu = line.split("|")[0].split(":")[1]
        except: pass

    # 3. LOGIKA TRIGGER FOTO & COUNTER (BERDASARKAN VISUAL)
    if skor > THRESHOLD_SKOR:
        last_seen_time = time.time() # Update waktu terakhir objek terlihat
        
        if not is_locked:
            # Aksi saat benda baru pertama kali masuk frame
            total_saat_ini = get_total_barang(nama_terdeteksi)
            timestamp = time.strftime("%H%M%S")
            file_name = f"{nama_terdeteksi}_ke{total_saat_ini}_{timestamp}.jpg"
            
            # Simpan Foto & Database
            cv2.imwrite(os.path.join(SAVE_PATH, file_name), frame)
            cursor.execute("INSERT INTO deteksi (waktu, nama_barang, suhu, total_ke, path_foto) VALUES (?, ?, ?, ?, ?)",
                           (time.strftime("%Y-%m-%d %H:%M:%S"), nama_terdeteksi, val_suhu, total_saat_ini, file_name))
            conn.commit()
            
            display_msg = f"DIPOTRET: {nama_terdeteksi} (Total: {total_saat_ini})"
            print(f"[*] Tersimpan: {file_name}")
            is_locked = True # Kunci agar tidak memotret lagi
    
    else:
        # Jika objek tidak terlihat selama 1.5 detik, buka kunci untuk objek berikutnya
        if is_locked and (time.time() - last_seen_time > 1.5):
            is_locked = False
            display_msg = "Menunggu Barang Baru..."

    # --- UI OVERLAY ---
    # Atas: Data Sensor
    cv2.rectangle(display_frame, (0, 0), (display_frame.shape[1], 45), (0, 0, 0), -1)
    cv2.putText(display_frame, latest_data, (15, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
    
    # Bawah: Status Deteksi & Counter
    cv2.rectangle(display_frame, (0, 435), (display_frame.shape[1], 480), (50, 50, 50), -1)
    cv2.putText(display_frame, display_msg, (15, 465), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

    cv2.imshow('Sistem Identifikasi & Counter Visual', display_frame)

    if cv2.waitKey(1) & 0xFF == ord('q'): break

cap.release()
cv2.destroyAllWindows()
conn.close()
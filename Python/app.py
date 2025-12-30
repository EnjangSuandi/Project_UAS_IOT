from flask import Flask, render_template, Response, request, jsonify, send_file
import cv2
import face_recognition
import numpy as np
import datetime
import time
import os
import pandas as pd
import sqlite3

# --- KONFIGURASI FLASK ---
app = Flask(__name__, template_folder='tampilan')
CAMERA_URL = 'http://192.168.18.99:8080/video' # Pastikan IP Benar

# Variabel Global
door_status = "CLOSE" 
sensor_data = {"temp": 0, "vib": 0, "machine": 0}
employee_log = []
last_db_save_time = 0 
last_logged_time = {} 
vibration_occurred_in_minute = 0 

# --- SETUP FOLDER & DB ---
path_sumber_foto = "data_pegawai"
path_hasil_foto = os.path.join("static", "data_pegawai_masuk")
path_laporan = "laporan_kehadiran_pegawai" 
os.makedirs(path_sumber_foto, exist_ok=True)
os.makedirs(path_hasil_foto, exist_ok=True) 
os.makedirs(path_laporan, exist_ok=True)
DB_NAME = "factory.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS suhu_log 
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, waktu DATETIME, suhu REAL, getaran INTEGER)''')
    conn.commit()
    conn.close()
init_db()

# --- LOAD WAJAH ---
known_faces, known_names = [], []
for filename in os.listdir(path_sumber_foto):
    if filename.endswith((".jpg", ".png", ".jpeg")):
        try:
            img = face_recognition.load_image_file(os.path.join(path_sumber_foto, filename))
            encoding = face_recognition.face_encodings(img)[0]
            known_faces.append(encoding)
            known_names.append(os.path.splitext(filename)[0])
        except: pass

# --- FUNGSI KAMERA ---
def gen_frames():
    global door_status, employee_log, last_logged_time
    cap = cv2.VideoCapture(CAMERA_URL)
    frame_count = 0
    face_locations, face_names = [], []

    while True:
        success, frame = cap.read()
        if not success: break
        small_frame = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
        rgb_small_frame = small_frame[:, :, ::-1]

        if frame_count % 5 == 0: 
            face_locations = face_recognition.face_locations(rgb_small_frame)
            face_encodings = face_recognition.face_encodings(rgb_small_frame, face_locations)
            face_names = []
            for face_encoding in face_encodings:
                matches = face_recognition.compare_faces(known_faces, face_encoding, tolerance=0.45)
                name = "Unknown"
                if True in matches:
                    idx = matches.index(True)
                    name = known_names[idx]
                    current_time = time.time()
                    if name not in last_logged_time or (current_time - last_logged_time[name] > 15):
                        last_logged_time[name] = current_time
                        img_name = f"{name}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
                        cv2.imwrite(os.path.join(path_hasil_foto, img_name), frame)
                        employee_log.append({
                            "name": name, "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "status": "AKSES DITERIMA (MENUNGGU OPERATOR)", "image_file": img_name
                        })
                face_names.append(name)
        frame_count += 1
        for (top, right, bottom, left), name in zip(face_locations, face_names):
            top *= 4; right *= 4; bottom *= 4; left *= 4
            color = (0, 255, 0) if name != "Unknown" else (0, 0, 255)
            cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
            cv2.putText(frame, name, (left, bottom + 25), cv2.FONT_HERSHEY_DUPLEX, 0.8, (255, 255, 255), 1)
        ret, buffer = cv2.imencode('.jpg', frame)
        yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

# --- ROUTES ---
@app.route('/')
def index(): return render_template('dashboard.html')

@app.route('/video_feed')
def video_feed(): return Response(gen_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/api/data', methods=['POST'])
def receive_data():
    global sensor_data, last_db_save_time, vibration_occurred_in_minute
    sensor_data = request.json
    
    if sensor_data['vib'] == 1:
        vibration_occurred_in_minute = 1
    
    if time.time() - last_db_save_time > 60:
        try:
            conn = sqlite3.connect(DB_NAME)
            c = conn.cursor()
            c.execute("INSERT INTO suhu_log (waktu, suhu, getaran) VALUES (?, ?, ?)", 
                      (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), 
                       sensor_data['temp'], 
                       vibration_occurred_in_minute)) 
            conn.commit()
            conn.close()
            last_db_save_time = time.time()
            vibration_occurred_in_minute = 0 
        except: pass

    return door_status

@app.route('/api/status')
def get_status(): return jsonify({"door": door_status, "sensors": sensor_data, "logs": employee_log})

@app.route('/api/control_door', methods=['POST'])
def control_door():
    global door_status
    cmd = request.json.get('action')
    if cmd == 'open': door_status = 'OPEN'
    elif cmd == 'close': door_status = 'CLOSE'
    return "OK"

# --- API GRAFIK (HANYA SUHU) ---
@app.route('/api/history_stats')
def history_stats():
    mode = request.args.get('mode', 'jam')
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    labels, temp = [], []
    try:
        if mode == 'jam':
            c.execute("SELECT strftime('%H:%M', waktu), suhu FROM suhu_log WHERE waktu >= datetime('now', '-1 hour') ORDER BY waktu ASC")
        elif mode == 'hari':
            c.execute("SELECT strftime('%H:00', waktu), AVG(suhu) FROM suhu_log WHERE waktu >= datetime('now', '-24 hours') GROUP BY strftime('%H', waktu) ORDER BY waktu ASC")
        elif mode == 'bulan':
            c.execute("SELECT strftime('%Y-%m-%d', waktu), AVG(suhu) FROM suhu_log WHERE waktu >= datetime('now', '-30 days') GROUP BY strftime('%d', waktu) ORDER BY waktu ASC")
        for row in c.fetchall():
            labels.append(row[0])
            temp.append(round(row[1], 1))
    except: pass
    finally: conn.close()
    return jsonify({"labels": labels, "temp": temp})

# --- API BARU: STATISTIK GETARAN ---
@app.route('/api/vibration_analytics')
def vibration_analytics():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    now = datetime.datetime.now()
    
    # 1. Harian (Hari ini mulai jam 00:00)
    day_start = now.strftime("%Y-%m-%d 00:00:00")
    c.execute("SELECT SUM(getaran) FROM suhu_log WHERE waktu >= ?", (day_start,))
    daily = c.fetchone()[0] or 0
    
    # 2. Mingguan (7 Hari Terakhir)
    week_start = (now - datetime.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    c.execute("SELECT SUM(getaran) FROM suhu_log WHERE waktu >= ?", (week_start,))
    weekly = c.fetchone()[0] or 0
    
    # 3. Bulanan (Tanggal 1 bulan ini)
    month_start = now.strftime("%Y-%m-01 00:00:00")
    c.execute("SELECT SUM(getaran) FROM suhu_log WHERE waktu >= ?", (month_start,))
    monthly = c.fetchone()[0] or 0
    
    conn.close()
    return jsonify({"daily": daily, "weekly": weekly, "monthly": monthly})

@app.route('/api/export_excel')
def export_excel():
    if not employee_log: return "Log Kosong", 400
    df = pd.DataFrame(employee_log)
    if 'name' in df.columns:
        df = df[['name', 'time', 'status']]
        df.columns = ['Nama', 'Waktu', 'Status']
        fname = f"Laporan_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        fpath = os.path.join(path_laporan, fname)
        df.to_excel(fpath, index=False)
        return send_file(fpath, as_attachment=True)
    return "Data Error", 400

@app.route('/api/clear_logs', methods=['POST'])
def clear_logs():
    global employee_log, last_logged_time
    employee_log = []
    last_logged_time = {}
    for f in os.listdir(path_hasil_foto):
        try: os.remove(os.path.join(path_hasil_foto, f))
        except: pass
    return "Bersih", 200

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
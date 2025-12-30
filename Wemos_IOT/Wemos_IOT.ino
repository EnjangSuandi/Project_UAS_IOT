#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <DHT.h>
#include <Servo.h>

// --- KONFIGURASI WIFI & SERVER ---
const char* ssid = "ASRAMA MUSAS";
const char* password = "Madinahmuhammadiyah";
const char* serverIP = "192.168.18.180"; 
const int serverPort = 5000;

// --- PIN DEFINITION ---
#define DHTPIN D4
#define DHTTYPE DHT11
#define TRIG_PIN D5
#define ECHO_PIN D6
#define SERVO_PIN D2
#define VIBRATION_PIN D7
#define BUZZER_PIN D1
#define RELAY_PIN D3

DHT dht(DHTPIN, DHTTYPE);
Servo myServo;
WiFiClient client;
HTTPClient http;

// --- VARIABEL LOGIKA ---
bool machineActive = false;    
bool safetyLockout = false; 

// VARIABEL BARU: TIMER MESIN 5 DETIK
unsigned long machineStartTime = 0; // Mencatat waktu mulai mesin nyala
bool cycleFinished = false;         // Menandai apakah durasi 5 detik sudah selesai

// Variabel Buzzer
unsigned long buzzerStartTime = 0;
int buzzerDuration = 0;
bool buzzerActive = false;

// Variabel Servo
String lastDoorCommand = "CLOSE";
int currentServoPos = -1; 

// Batas Suhu
float BATAS_SUHU = 29.5; 

// --- TIMER (MULTITASKING) ---
unsigned long lastSensorTime = 0;
unsigned long lastNetworkTime = 0;
const long sensorInterval = 100;  
const long networkInterval = 500; 

void setup() {
  Serial.begin(115200);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(VIBRATION_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(RELAY_PIN, OUTPUT);
  
  dht.begin();
  myServo.attach(SERVO_PIN);
  
  moveServo(90); 
  digitalWrite(RELAY_PIN, HIGH); // OFF

  WiFi.begin(ssid, password);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500); Serial.print(".");
  }
}

void loop() {
  unsigned long currentMillis = millis();

  // ============================================================
  // TUGAS 1: CEK SENSOR & KONTROL RELAY (LOGIKA TIMER 5 DETIK)
  // ============================================================
  if (currentMillis - lastSensorTime >= sensorInterval) {
    lastSensorTime = currentMillis;

    // 1. Baca Sensor Bahaya
    float temp = dht.readTemperature();
    int vibration = digitalRead(VIBRATION_PIN);
    if (isnan(temp)) temp = 0;

    // 2. Logika Keamanan (Safety Lockout)
    if (temp > BATAS_SUHU || vibration == HIGH) {
      safetyLockout = true;
      machineActive = false;
      digitalWrite(RELAY_PIN, HIGH); // Matikan Mesin
      digitalWrite(BUZZER_PIN, HIGH); // Buzzer ON Terus
      buzzerActive = false; 
    } else {
      if (safetyLockout) {
        safetyLockout = false;
        digitalWrite(BUZZER_PIN, LOW); // Buzzer OFF
      }
    }

    // 3. Logika Ultrasonik + Timer 5 Detik
    if (!safetyLockout) {
      digitalWrite(TRIG_PIN, LOW); delayMicroseconds(2);
      digitalWrite(TRIG_PIN, HIGH); delayMicroseconds(10);
      digitalWrite(TRIG_PIN, LOW);
      long duration = pulseIn(ECHO_PIN, HIGH, 30000); 
      float distance = duration * 0.034 / 2;
      
      if (duration == 0) distance = 999; 

      // --- LOGIKA BARU DI SINI ---
      if (distance > 0 && distance < 50) {
        // Ada orang didepan sensor
        
        // Cek apakah siklus 5 detik sudah selesai sebelumnya?
        if (!cycleFinished) {
          
          if (!machineActive) {
             // START MESIN (Baru deteksi)
             machineActive = true;
             digitalWrite(RELAY_PIN, LOW); // Relay ON
             machineStartTime = currentMillis; // Catat waktu mulai
          } else {
             // SEDANG NYALA: Cek Durasi
             if (currentMillis - machineStartTime >= 5000) {
                // SUDAH 5 DETIK -> MATIKAN
                machineActive = false;
                digitalWrite(RELAY_PIN, HIGH); // Relay OFF
                cycleFinished = true; // Kunci agar tidak nyala lagi sampai orang pergi
             }
          }
        }
        // Jika cycleFinished == true, mesin tetap mati meski orang masih berdiri

      } else {
        // Orang Pergi / Jarak Jauh -> RESET SEMUA
        machineActive = false;
        digitalWrite(RELAY_PIN, HIGH); // Relay OFF
        cycleFinished = false; // Buka kunci, siap untuk siklus baru
      }
    } else {
      digitalWrite(RELAY_PIN, HIGH);
    }
  }

  // ============================================================
  // TUGAS 2: KOMUNIKASI SERVER
  // ============================================================
  if (currentMillis - lastNetworkTime >= networkInterval) {
    lastNetworkTime = currentMillis;

    if (WiFi.status() == WL_CONNECTED) {
      float tempSend = dht.readTemperature(); 
      if (isnan(tempSend)) tempSend = 0;
      int vibSend = digitalRead(VIBRATION_PIN);

      String url = "http://" + String(serverIP) + ":" + String(serverPort) + "/api/data";
      String payload = "{\"temp\":" + String(tempSend) + 
                       ",\"vib\":" + String(vibSend) + 
                       ",\"machine\":" + String(machineActive ? 1 : 0) + "}";

      http.begin(client, url);
      http.addHeader("Content-Type", "application/json");
      int httpCode = http.POST(payload);

      if (httpCode > 0) {
        String response = http.getString();
        if (response == "OPEN") {
          moveServo(180); 
          if (lastDoorCommand == "CLOSE") {
              triggerBuzzer(2000);
              lastDoorCommand = "OPEN";
          }
        } else {
          moveServo(90); 
          lastDoorCommand = "CLOSE";
        }
      }
      http.end();
    }
  }

  // ============================================================
  // TUGAS 3: BUZZER PINTU
  // ============================================================
  if (buzzerActive && !safetyLockout) {
    if (currentMillis - buzzerStartTime >= buzzerDuration) {
      digitalWrite(BUZZER_PIN, LOW); 
      buzzerActive = false;
    } else {
      digitalWrite(BUZZER_PIN, HIGH);
    }
  }
}

// --- FUNGSI PENDUKUNG ---
void moveServo(int targetPos) {
  if (currentServoPos != targetPos) {
    myServo.write(targetPos);
    currentServoPos = targetPos;
  }
}

void triggerBuzzer(int duration) {
  if (!safetyLockout) {
      buzzerActive = true;
      buzzerStartTime = millis();
      buzzerDuration = duration;
      digitalWrite(BUZZER_PIN, HIGH);
  }
}
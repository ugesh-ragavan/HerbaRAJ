/*
  INBA Room Hub V1
  ESP32 WROOM + 4-channel 5V relay board + OLED + touch + IR sensor

  Bench-test version: Relay 1 and Relay 2 control low-voltage LEDs through
  relay contacts. Do NOT connect mains voltage during this prototype test.

  Required Arduino libraries:
    - U8g2 by oliver

  Built-in ESP32 libraries:
    - WiFi.h
    - WebServer.h
    - Wire.h
*/

#include <WiFi.h>
#include <WebServer.h>
#include <Wire.h>
#include <U8g2lib.h>

// ------------------------- Pins -------------------------
const uint8_t RELAY_LIGHT_PIN = 25;  // Relay IN1
const uint8_t RELAY_FAN_PIN   = 26;  // Relay IN2
const uint8_t RELAY_AUX1_PIN  = 33;  // Relay IN3, spare
const uint8_t RELAY_AUX2_PIN  = 13;  // Relay IN4, spare

const uint8_t IR_PIN          = 27;
const uint8_t TOUCH_PIN       = 32;
const uint8_t BUZZER_PIN      = 14;  // optional active buzzer

const uint8_t OLED_SDA_PIN    = 21;
const uint8_t OLED_SCL_PIN    = 22;

// Most relay boards like the HW-316 are active-low.
// If your relay behaves backwards, change this to false.
const bool RELAY_ACTIVE_LOW = true;

// Many LM393 IR obstacle modules output LOW when an object is detected.
// Change to false if the sensor status is reversed.
const bool IR_ACTIVE_LOW = true;

// TTP223 touch modules normally output HIGH when touched.
const bool TOUCH_ACTIVE_HIGH = true;

// ------------------------- Wi-Fi AP -------------------------
const char* AP_SSID = "INBA-ROOM";
const char* AP_PASSWORD = "inbaroom123";  // 8+ characters

WebServer server(80);

// SSD1306 is common. If the OLED stays blank, try the SH1106 line shown below.
U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(
  U8G2_R0,
  U8X8_PIN_NONE,
  OLED_SCL_PIN,
  OLED_SDA_PIN
);

// Alternative for many 1.3-inch OLEDs:
// U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(
//   U8G2_R0, U8X8_PIN_NONE, OLED_SCL_PIN, OLED_SDA_PIN
// );

bool lightState = false;
bool fanState = false;
bool aux1State = false;
bool aux2State = false;
uint8_t displayPage = 0;
unsigned long bootMillis = 0;
unsigned long lastTouchMillis = 0;
unsigned long lastDisplayMillis = 0;
unsigned long lastBeepMillis = 0;

bool lastTouch = false;

// ------------------------- Helpers -------------------------
void writeRelay(uint8_t pin, bool on) {
  bool outputLevel;
  if (RELAY_ACTIVE_LOW) {
    outputLevel = !on;
  } else {
    outputLevel = on;
  }
  digitalWrite(pin, outputLevel ? HIGH : LOW);
}

void applyOutputs() {
  writeRelay(RELAY_LIGHT_PIN, lightState);
  writeRelay(RELAY_FAN_PIN, fanState);
  writeRelay(RELAY_AUX1_PIN, aux1State);
  writeRelay(RELAY_AUX2_PIN, aux2State);
}

void beep(uint16_t durationMs = 60) {
  digitalWrite(BUZZER_PIN, HIGH);
  delay(durationMs);
  digitalWrite(BUZZER_PIN, LOW);
  lastBeepMillis = millis();
}

bool irDetected() {
  int value = digitalRead(IR_PIN);
  return IR_ACTIVE_LOW ? (value == LOW) : (value == HIGH);
}

bool touchDetected() {
  int value = digitalRead(TOUCH_PIN);
  return TOUCH_ACTIVE_HIGH ? (value == HIGH) : (value == LOW);
}

String onOff(bool value) {
  return value ? "ON" : "OFF";
}

String htmlPage() {
  String html;
  html.reserve(5000);
  html += F(R"rawliteral(
<!doctype html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>INBA Room Hub</title>
<style>
  body { font-family: Arial, sans-serif; background:#10131a; color:#eef2f7; margin:0; padding:20px; }
  .wrap { max-width:560px; margin:auto; }
  h1 { color:#63d8ff; margin-bottom:4px; }
  .sub { color:#9aa8b8; margin-top:0; }
  .card { background:#1a202b; border:1px solid #2d3948; border-radius:14px; padding:16px; margin:12px 0; }
  .row { display:flex; justify-content:space-between; align-items:center; gap:12px; }
  .state { font-size:22px; font-weight:bold; }
  button { border:0; border-radius:10px; padding:13px 18px; color:white; background:#246bfe; font-size:16px; cursor:pointer; }
  button.off { background:#475467; }
  button.danger { background:#c33c4d; width:100%; }
  .info { color:#b7c3d0; line-height:1.7; }
  .on { color:#62ef9b; } .offtxt { color:#ff8795; }
</style>
</head>
<body>
<div class="wrap">
<h1>INBA Room Hub</h1>
<p class="sub">USB-powered bench prototype</p>
<div class="card"><div class="row"><span>Light / Relay 1</span><span id="light" class="state">...</span><button onclick="toggle('light')">Toggle</button></div></div>
<div class="card"><div class="row"><span>Fan / Relay 2</span><span id="fan" class="state">...</span><button onclick="toggle('fan')">Toggle</button></div></div>
<div class="card"><button class="danger" onclick="allOff()">ALL OFF</button></div>
<div class="card info">
<div>IR proximity: <b id="ir">...</b></div>
<div>Touch sensor: <b id="touch">...</b></div>
<div>OLED page: <b id="page">...</b></div>
<div>Uptime: <b id="uptime">...</b></div>
<div>Access point: <b>INBA-ROOM</b></div>
</div>
</div>
<script>
async function getStatus(){
  const r=await fetch('/api/status'); const s=await r.json();
  setState('light',s.light); setState('fan',s.fan);
  document.getElementById('ir').textContent=s.irDetected?'DETECTED':'CLEAR';
  document.getElementById('touch').textContent=s.touchDetected?'TOUCHED':'READY';
  document.getElementById('page').textContent=s.displayPage+1;
  document.getElementById('uptime').textContent=Math.floor(s.uptime/1000)+' s';
}
function setState(id,on){const e=document.getElementById(id); e.textContent=on?'ON':'OFF'; e.className='state '+(on?'on':'offtxt');}
async function toggle(device){await fetch('/api/'+device,{method:'POST'}); getStatus();}
async function allOff(){await fetch('/api/all-off',{method:'POST'}); getStatus();}
getStatus(); setInterval(getStatus,1500);
</script>
</body></html>
)rawliteral");
  return html;
}

void sendStatus() {
  String json = "{";
  json += "\"light\":" + String(lightState ? "true" : "false");
  json += ",\"fan\":" + String(fanState ? "true" : "false");
  json += ",\"aux1\":" + String(aux1State ? "true" : "false");
  json += ",\"aux2\":" + String(aux2State ? "true" : "false");
  json += ",\"irDetected\":" + String(irDetected() ? "true" : "false");
  json += ",\"touchDetected\":" + String(touchDetected() ? "true" : "false");
  json += ",\"displayPage\":" + String(displayPage);
  json += ",\"uptime\":" + String(millis() - bootMillis);
  json += "}";
  server.send(200, "application/json", json);
}

void allOff() {
  lightState = false;
  fanState = false;
  aux1State = false;
  aux2State = false;
  applyOutputs();
  beep(120);
  server.send(200, "application/json", "{\"ok\":true}");
}

void toggleLight() {
  lightState = !lightState;
  applyOutputs();
  beep();
  server.send(200, "application/json", "{\"ok\":true}");
}

void toggleFan() {
  fanState = !fanState;
  applyOutputs();
  beep();
  server.send(200, "application/json", "{\"ok\":true}");
}

void nextPage() {
  displayPage = (displayPage + 1) % 3;
  lastDisplayMillis = millis();
  beep();
  server.send(200, "application/json", "{\"ok\":true}");
}

void setupRoutes() {
  server.on("/", HTTP_GET, []() {
    server.send(200, "text/html", htmlPage());
  });
  server.on("/api/status", HTTP_GET, sendStatus);
  server.on("/api/light", HTTP_POST, toggleLight);
  server.on("/api/fan", HTTP_POST, toggleFan);
  server.on("/api/all-off", HTTP_POST, allOff);
  server.on("/api/display/next", HTTP_POST, nextPage);
  server.onNotFound([]() {
    server.send(404, "text/plain", "Not found");
  });
}

void drawDisplay() {
  oled.clearBuffer();
  oled.setFont(u8g2_font_6x10_tf);

  if (displayPage == 0) {
    oled.drawStr(0, 10, "INBA ROOM HUB");
    oled.drawHLine(0, 13, 128);
    oled.drawStr(0, 29, "LIGHT:");
    oled.drawStr(70, 29, lightState ? "ON" : "OFF");
    oled.drawStr(0, 44, "FAN:");
    oled.drawStr(70, 44, fanState ? "ON" : "OFF");
    oled.drawStr(0, 61, irDetected() ? "IR: DETECTED" : "IR: CLEAR");
  } else if (displayPage == 1) {
    oled.drawStr(0, 10, "SENSOR STATUS");
    oled.drawHLine(0, 13, 128);
    oled.drawStr(0, 29, irDetected() ? "IR: DETECTED" : "IR: CLEAR");
    oled.drawStr(0, 44, touchDetected() ? "TOUCH: YES" : "TOUCH: READY");
    oled.drawStr(0, 61, "Touch to change page");
  } else {
    oled.drawStr(0, 10, "NETWORK");
    oled.drawHLine(0, 13, 128);
    oled.drawStr(0, 29, "AP: INBA-ROOM");
    oled.drawStr(0, 44, "IP: 192.168.4.1");
    oled.drawStr(0, 61, "Web control ready");
  }

  oled.sendBuffer();
}

void setup() {
  Serial.begin(115200);
  delay(300);

  pinMode(RELAY_LIGHT_PIN, OUTPUT);
  pinMode(RELAY_FAN_PIN, OUTPUT);
  pinMode(RELAY_AUX1_PIN, OUTPUT);
  pinMode(RELAY_AUX2_PIN, OUTPUT);
  pinMode(IR_PIN, INPUT);
  pinMode(TOUCH_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);

  // Safe startup: all relays off before any other work.
  lightState = false;
  fanState = false;
  aux1State = false;
  aux2State = false;
  applyOutputs();
  digitalWrite(BUZZER_PIN, LOW);

  Wire.begin(OLED_SDA_PIN, OLED_SCL_PIN);
  oled.begin();
  oled.setContrast(180);
  drawDisplay();

  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASSWORD);
  Serial.println();
  Serial.println("INBA Room Hub started");
  Serial.print("Connect to Wi-Fi: ");
  Serial.println(AP_SSID);
  Serial.print("Open: http://");
  Serial.println(WiFi.softAPIP());

  setupRoutes();
  server.begin();
  bootMillis = millis();
  beep(80);
}

void loop() {
  server.handleClient();

  // Touch edge detection with a short debounce.
  bool touchNow = touchDetected();
  if (touchNow && !lastTouch && millis() - lastTouchMillis > 250) {
    displayPage = (displayPage + 1) % 3;
    lastTouchMillis = millis();
    lastDisplayMillis = millis();
    beep();
  }
  lastTouch = touchNow;

  // Refresh display periodically and after sensor/activity changes.
  if (millis() - lastDisplayMillis > 500) {
    drawDisplay();
    lastDisplayMillis = millis();
  }

  delay(2);
}

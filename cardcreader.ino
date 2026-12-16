#include <SPI.h>
#include <MFRC522.h>

// =====================================================================
// DISPLAY CONFIGURATION: Keep the option matching your QAPASS screen
// =====================================================================

// --- OPTION A: QAPASS LCD WITH I2C BACKPACK (Default) ---
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
 LiquidCrystal_I2C lcd(0x27, 16, 2);
#define USE_I2C

// --- OPTION B: QAPASS LCD WITHOUT I2C (16-Pin Direct) ---
#include <LiquidCrystal.h>
 //LiquidCrystal lcd(7, 6, 5, 4, 3, 2);

// =====================================================================

#define SS_PIN 10
#define RST_PIN 9
#define GREEN_LED A0
#define RED_LED A1
#define BUZZER A2

MFRC522 mfrc522(SS_PIN, RST_PIN);

void setup() {
  Serial.begin(9600);
  SPI.begin();
  mfrc522.PCD_Init();

  pinMode(GREEN_LED, OUTPUT);
  pinMode(RED_LED, OUTPUT);
  pinMode(BUZZER, OUTPUT);

#ifdef USE_I2C
  lcd.init();
  lcd.backlight();
#else
  lcd.begin(16, 2);
#endif

  showIdleScreen();
}

void loop() {
  if (!mfrc522.PICC_IsNewCardPresent() || !mfrc522.PICC_ReadCardSerial()) {
    return;
  }

  // Format UID as uppercase hex (e.g., "A1 B2 C3 D4")
  String scannedUID = "";
  for (byte i = 0; i < mfrc522.uid.size; i++) {
    if (mfrc522.uid.uidByte[i] < 0x10) scannedUID += "0";
    scannedUID += String(mfrc522.uid.uidByte[i], HEX);
    if (i < mfrc522.uid.size - 1) scannedUID += " ";
  }
  scannedUID.toUpperCase();

  // Send UID to computer Python script
  Serial.println("SCAN:" + scannedUID);

  // Wait up to 3 seconds for PC response
  unsigned long startTime = millis();
  while (!Serial.available() && millis() - startTime < 3000) {
    delay(10);
  }

  if (Serial.available()) {
    String reply = Serial.readStringUntil('\n');
    reply.trim();
    handleComputerReply(reply);
  } else {
    // Fallback if Python script is not running on PC
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print("PC Disconnected");
    lcd.setCursor(0, 1);
    lcd.print(scannedUID);
    alertError();
  }

  mfrc522.PICC_HaltA();
  mfrc522.PCD_StopCrypto1();

  delay(2000);
  digitalWrite(GREEN_LED, LOW);
  digitalWrite(RED_LED, LOW);
  showIdleScreen();
}

void handleComputerReply(String reply) {
  int commaIndex = reply.indexOf(',');
  String status = (commaIndex != -1) ? reply.substring(0, commaIndex) : reply;
  String message = (commaIndex != -1) ? reply.substring(commaIndex + 1) : "";

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(message.substring(0, 16));

  if (status == "OK") {
    lcd.setCursor(0, 1);
    lcd.print("Marked Present!");
    alertSuccess();
  } else if (status == "DUP") {
    lcd.setCursor(0, 1);
    lcd.print("Already Marked");
    alertDuplicate();
  } else if (status == "REG") {
    lcd.setCursor(0, 1);
    lcd.print("Registered!");
    alertSuccess();
  } else {
    lcd.setCursor(0, 1);
    lcd.print("Access Denied");
    alertError();
  }
}

void alertSuccess() {
  digitalWrite(GREEN_LED, HIGH);
  tone(BUZZER, 2000, 150);
  delay(180);
  tone(BUZZER, 2500, 150);
}

void alertDuplicate() {
  digitalWrite(GREEN_LED, HIGH);
  digitalWrite(RED_LED, HIGH);
  tone(BUZZER, 1200, 300);
}

void alertError() {
  digitalWrite(RED_LED, HIGH);
  for (int i = 0; i < 3; i++) {
    tone(BUZZER, 600, 120);
    delay(160);
  }
}

void showIdleScreen() {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Scan Student ID");
  lcd.setCursor(0, 1);
  lcd.print("System Ready...");
}

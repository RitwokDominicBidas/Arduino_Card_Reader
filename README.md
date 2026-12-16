# RFID School Attendance System

A desktop attendance application that reads RFID card UIDs from an Arduino,
matches them to student records, and stores check-ins in CSV files. The
Arduino sketch also drives an LCD, LEDs, and a buzzer.

## Project files

- `gui.py` — desktop attendance manager with student registration, live
  attendance, serial-port selection, and CSV export.
- `parents_email.py` — GUI variant that can email a parent/guardian after a
  successful check-in.
- `attendance_manger.py` — command-line variant with interactive registration
  for unknown cards. The filename is intentionally spelled as it exists in
  this project.
- `cardcreader.ino` — Arduino firmware for the RFID reader and indicators.
- `requirements.txt` — pinned Python package dependency.

The GUI variants use different student CSV columns: `gui.py` expects
`UID,Student_ID,Full_Name,Class`, while `parents_email.py` adds `Parent_Email`.
Use one variant at a time with its matching `students.csv` format.

## Requirements

- Python 3.8 or newer.
- Tkinter, normally included with Python on Windows and macOS. Some Linux
  distributions package it separately (for example, `python3-tk`).
- Arduino IDE and a compatible Arduino board.
- An MFRC522 RFID reader and RFID cards/tags.
- For the default LCD setup: a 16x2 I2C LCD (address `0x27`).
- Arduino libraries: **MFRC522** and **LiquidCrystal_I2C**. `SPI`, `Wire`, and
  `LiquidCrystal` are included with the Arduino platform.

## Install and run the Python application

Open a terminal in the project folder. Create and activate a virtual
environment, then install the pinned dependency:

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python gui.py
```

If PowerShell does not recognize `python`, install Python and enable its PATH
option, or use the Python launcher (`py`) in place of `python`.

### macOS or Linux

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python gui.py
```

To run another application mode, replace `python gui.py` with one of:

```sh
python parents_email.py
python attendance_manger.py
```

On Windows, use the same commands from the activated PowerShell environment.
The command-line mode uses the serial port configured by `SERIAL_PORT` near
the top of `attendance_manger.py` (default: `COM8`). The GUI modes let you
select a detected port in the application.

## Configure the Arduino

1. In Arduino IDE, install the **MFRC522** and **LiquidCrystal_I2C** libraries.
2. Open `cardcreader.ino`, select the board and its connected port, then
   compile and upload the sketch.
3. For an Arduino Uno-style SPI connection, connect the MFRC522 `SDA/SS` to
   D10, `RST` to D9, `SCK` to D13, `MOSI` to D11, and `MISO` to D12. Connect
   the reader to **3.3V** and GND; do not power the MFRC522 from 5V.
4. The sketch uses an I2C LCD by default: connect LCD `SDA`/`SCL` to the
   board's I2C pins (A4/A5 on an Uno) and confirm its I2C address is `0x27`.
   The LEDs are assigned to A0/A1 and the buzzer to A2.
5. Connect the Arduino to the computer. Close Arduino IDE Serial Monitor and
   Serial Plotter before connecting from the Python app, because only one
   program can use a serial port at a time.

The Python applications and sketch communicate at **9600 baud**. Select the
Arduino's serial port in the GUI and click **Connect**, then scan a card.

## Email notifications

`parents_email.py` sends email through Gmail SMTP over SSL when email is
enabled and the student has a parent/guardian email address. Configure these
environment variables in the terminal before starting it:

- `EMAIL_ENABLED` — set to `true` to enable sending; defaults to `false`.
- `EMAIL_SENDER` — the Gmail sender address.
- `EMAIL_APP_PASSWORD` — a Google App Password (not the normal account
  password).
- `SCHOOL_NAME` — the school name shown in the message.

Set these in your operating system's environment or a local shell session.
Do not put real passwords in source code or commit them to GitHub. Email
remains disabled unless enabled and valid sender credentials are supplied.

## Local data and privacy

The applications create or update `students.csv` and `attendance_log.csv` in
the project folder. These files contain student identifiers and attendance
records, so they are excluded by `.gitignore` and should not be uploaded or
shared. Keep a separate secure backup if the records matter. On a fresh
checkout, the files are created when an application starts; add student
records through the GUI or the command-line registration prompt.

## Troubleshooting

- **No serial port appears:** reconnect the Arduino, install its board driver
  if required, and click **Refresh** in the GUI.
- **Port is busy or connection fails:** close Serial Monitor/Serial Plotter
  and any other application using the port.
- **`No module named serial`:** activate the virtual environment and run
  `python -m pip install -r requirements.txt` again. The package is named
  `pyserial` but imported in Python as `serial`.
- **Tkinter is unavailable:** install the Tk/Tcl component for your Python
  distribution (on Debian/Ubuntu, commonly `sudo apt install python3-tk`).
- **LCD is blank:** check the I2C wiring/address and verify that the
  `LiquidCrystal_I2C` library matches the `lcd.init()` API used by the sketch.

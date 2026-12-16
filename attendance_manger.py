import csv
import os
from datetime import datetime
import serial

# Change this to match your Arduino's port in Arduino IDE -> Tools -> Port
SERIAL_PORT = "COM8"
BAUD_RATE = 9600

STUDENTS_FILE = "students.csv"
ATTENDANCE_FILE = "attendance_log.csv"


def init_files():
    if not os.path.exists(STUDENTS_FILE):
        with open(STUDENTS_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["UID", "Student_ID", "Full_Name", "Class"])

    if not os.path.exists(ATTENDANCE_FILE):
        with open(ATTENDANCE_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Time", "UID", "Student_ID", "Full_Name", "Class", "Status"])


def load_students():
    students = {}
    with open(STUDENTS_FILE, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            students[row["UID"].strip().upper()] = row
    return students


def has_checked_in_today(uid, today_str):
    with open(ATTENDANCE_FILE, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["UID"] == uid and row["Date"] == today_str:
                return True
    return False


def log_attendance(student, status):
    now = datetime.now()
    with open(ATTENDANCE_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            now.strftime("%Y-%m-%d"),
            now.strftime("%H:%M:%S"),
            student["UID"],
            student["Student_ID"],
            student["Full_Name"],
            student["Class"],
            status,
        ])


def register_new_student(uid):
    print(f"\n[NEW CARD DETECTED] UID: {uid}")
    choice = input("Register this card now? (y/n): ").strip().lower()
    if choice != "y":
        return None

    student_id = input("Enter Student ID / Matric No: ").strip()
    full_name = input("Enter Student Full Name: ").strip()
    student_class = input("Enter Class / Department: ").strip()

    new_student = {
        "UID": uid,
        "Student_ID": student_id,
        "Full_Name": full_name,
        "Class": student_class,
    }

    with open(STUDENTS_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([uid, student_id, full_name, student_class])

    print(f"Saved {full_name} to {STUDENTS_FILE}!\n")
    return new_student


def main():
    init_files()
    print(f"Connecting to Arduino on {SERIAL_PORT}...")
    ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)
    print("Connected! Tap any RFID card on the reader...\n")

    while True:
        if ser.in_waiting > 0:
            line = ser.readline().decode("utf-8", errors="ignore").strip()
            if not line.startswith("SCAN:"):
                continue

            uid = line.replace("SCAN:", "").strip().upper()
            students = load_students()
            today_str = datetime.now().strftime("%Y-%m-%d")

            if uid in students:
                student = students[uid]
                if has_checked_in_today(uid, today_str):
                    print(f"[DUPLICATE] {student['Full_Name']} ({uid}) already checked in today.")
                    ser.write(f"DUP,{student['Full_Name']}\n".encode("utf-8"))
                else:
                    log_attendance(student, "PRESENT")
                    print(f"[PRESENT] {student['Full_Name']} ({student['Student_ID']}) logged at {datetime.now().strftime('%H:%M:%S')}")
                    ser.write(f"OK,{student['Full_Name']}\n".encode("utf-8"))
            else:
                ser.write(b"ERR,Unregistered\n")
                new_student = register_new_student(uid)
                if new_student:
                    log_attendance(new_student, "PRESENT")
                    print(f"[REGISTERED & PRESENT] {new_student['Full_Name']} logged.\n")


if __name__ == "__main__":
    main()

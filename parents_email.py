import csv
import os
import threading
import time
import smtplib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import serial
import serial.tools.list_ports


# Email is opt-in and credentials are read from the local environment.
EMAIL_ENABLED = os.environ.get("EMAIL_ENABLED", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
EMAIL_SENDER = os.environ.get("EMAIL_SENDER", "").strip()
EMAIL_APP_PASSWORD = os.environ.get("EMAIL_APP_PASSWORD", "")
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465  # Gmail SSL port
SCHOOL_NAME = os.environ.get("SCHOOL_NAME", "Your School Name").strip()

BAUD_RATE = 9600
SERIAL_TIMEOUT = 0.2
ARDUINO_RESET_DELAY = 2
STUDENTS_FILE = Path(__file__).resolve().parent / "students.csv"
ATTENDANCE_FILE = Path(__file__).resolve().parent / "attendance_log.csv"
STUDENT_FIELDS = ("UID", "Student_ID", "Full_Name", "Class", "Parent_Email")
ATTENDANCE_FIELDS = (
    "Date",
    "Time",
    "UID",
    "Student_ID",
    "Full_Name",
    "Class",
    "Status",
)
UID_PLACEHOLDER = "Tap a card to capture its UID"


class AttendanceApp:
    def __init__(self, root):
        self.root = root
        self.root.title("School RFID Attendance Management System")
        self.root.geometry("1020x680")
        self.root.minsize(820, 560)
        self.root.configure(bg="#f4f6f9")

        self.ser = None
        self.running = False
        self.stop_event = threading.Event()
        self.write_lock = threading.Lock()
        self.latest_uid = ""
        self.last_scanned_uid = tk.StringVar(value=UID_PLACEHOLDER)

        self.build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        try:
            self.init_files()
            self.refresh_tables()
        except (OSError, csv.Error, ValueError) as exc:
            messagebox.showerror("Data File Error", str(exc), parent=self.root)
        self.refresh_ports()

    def init_files(self):
        # Create or validate the attendance file.
        if not ATTENDANCE_FILE.exists() or ATTENDANCE_FILE.stat().st_size == 0:
            with ATTENDANCE_FILE.open("w", newline="", encoding="utf-8") as file:
                csv.writer(file).writerow(ATTENDANCE_FIELDS)
        else:
            with ATTENDANCE_FILE.open("r", newline="", encoding="utf-8-sig") as file:
                header = next(csv.reader(file), None)
            if tuple(header or ()) != ATTENDANCE_FIELDS:
                raise ValueError(
                    f"{ATTENDANCE_FILE.name} has an unexpected header. "
                    f"Expected: {', '.join(ATTENDANCE_FIELDS)}"
                )

        # Create students.csv or upgrade the old four-column format by
        # adding Parent_Email while preserving all existing student records.
        if not STUDENTS_FILE.exists() or STUDENTS_FILE.stat().st_size == 0:
            with STUDENTS_FILE.open("w", newline="", encoding="utf-8") as file:
                csv.writer(file).writerow(STUDENT_FIELDS)
            return

        with STUDENTS_FILE.open("r", newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            old_fields = tuple(reader.fieldnames or ())
            rows = list(reader)

        old_fields_without_email = ("UID", "Student_ID", "Full_Name", "Class")
        if old_fields == old_fields_without_email:
            backup_path = STUDENTS_FILE.with_name("students_backup_before_email.csv")
            if not backup_path.exists():
                import shutil
                shutil.copy2(STUDENTS_FILE, backup_path)

            with STUDENTS_FILE.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=STUDENT_FIELDS)
                writer.writeheader()
                for row in rows:
                    writer.writerow({
                        "UID": row.get("UID", ""),
                        "Student_ID": row.get("Student_ID", ""),
                        "Full_Name": row.get("Full_Name", ""),
                        "Class": row.get("Class", ""),
                        "Parent_Email": "",
                    })
        elif old_fields != STUDENT_FIELDS:
            raise ValueError(
                f"{STUDENTS_FILE.name} has an unexpected header. "
                f"Expected: {', '.join(STUDENT_FIELDS)}"
            )

    def build_ui(self):
        top_frame = tk.Frame(self.root, bg="#1e293b", padx=15, pady=10)
        top_frame.pack(fill="x")

        tk.Label(
            top_frame,
            text="Arduino Port:",
            fg="white",
            bg="#1e293b",
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")

        self.port_combo = ttk.Combobox(top_frame, width=18, state="readonly")
        self.port_combo.pack(side="left", padx=8)

        tk.Button(
            top_frame,
            text="Refresh",
            command=self.refresh_ports,
            bg="#475569",
            fg="white",
            relief="flat",
            padx=8,
        ).pack(side="left")

        self.connect_btn = tk.Button(
            top_frame,
            text="Connect",
            command=self.toggle_connection,
            bg="#16a34a",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=12,
        )
        self.connect_btn.pack(side="left", padx=8)

        self.status_label = tk.Label(
            top_frame,
            text="● Disconnected",
            fg="#f87171",
            bg="#1e293b",
            font=("Segoe UI", 10, "bold"),
        )
        self.status_label.pack(side="right")

        banner = tk.Frame(self.root, bg="#e2e8f0", pady=10, padx=15)
        banner.pack(fill="x")

        self.live_msg = tk.Label(
            banner,
            text="Ready: connect the Arduino and tap an RFID card",
            font=("Segoe UI", 12, "bold"),
            bg="#e2e8f0",
            fg="#0f172a",
            anchor="w",
        )
        self.live_msg.pack(side="left", fill="x", expand=True)

        self.count_label = tk.Label(
            banner,
            text="Present Today: 0",
            font=("Segoe UI", 11, "bold"),
            bg="#e2e8f0",
            fg="#1d4ed8",
        )
        self.count_label.pack(side="right")

        notebook = ttk.Notebook(self.root)
        notebook.pack(fill="both", expand=True, padx=12, pady=10)

        attendance_tab = tk.Frame(notebook, bg="white")
        notebook.add(attendance_tab, text="  Attendance Log  ")

        attendance_toolbar = tk.Frame(attendance_tab, bg="white", pady=8, padx=8)
        attendance_toolbar.pack(fill="x")
        tk.Button(
            attendance_toolbar,
            text="Export Attendance CSV",
            command=self.export_attendance,
            bg="#2563eb",
            fg="white",
            relief="flat",
            padx=12,
            pady=4,
        ).pack(side="right")
        tk.Button(
            attendance_toolbar,
            text="Refresh Log",
            command=self.refresh_tables,
            bg="#64748b",
            fg="white",
            relief="flat",
            padx=10,
            pady=4,
        ).pack(side="right", padx=6)

        self.att_tree = self.create_tree(
            attendance_tab,
            ATTENDANCE_FIELDS,
            height=18,
            widths=(105, 95, 140, 120, 190, 145, 95),
        )

        registration_tab = tk.Frame(notebook, bg="white")
        notebook.add(registration_tab, text="  Register Students  ")

        form_frame = tk.LabelFrame(
            registration_tab,
            text=" Register New Student Card ",
            bg="white",
            font=("Segoe UI", 10, "bold"),
            padx=15,
            pady=10,
        )
        form_frame.pack(fill="x", padx=10, pady=10)

        tk.Label(form_frame, text="Scanned Card UID:", bg="white").grid(
            row=0, column=0, sticky="w", pady=4
        )
        tk.Entry(
            form_frame,
            textvariable=self.last_scanned_uid,
            state="readonly",
            width=28,
            font=("Consolas", 10, "bold"),
        ).grid(row=0, column=1, padx=8, pady=4)

        tk.Label(form_frame, text="Student ID / Matric:", bg="white").grid(
            row=0, column=2, sticky="w", padx=10
        )
        self.entry_id = tk.Entry(form_frame, width=25)
        self.entry_id.grid(row=0, column=3, pady=4)

        tk.Label(form_frame, text="Full Name:", bg="white").grid(
            row=1, column=0, sticky="w", pady=4
        )
        self.entry_name = tk.Entry(form_frame, width=28)
        self.entry_name.grid(row=1, column=1, padx=8, pady=4)

        tk.Label(form_frame, text="Class / Dept:", bg="white").grid(
            row=1, column=2, sticky="w", padx=10
        )
        self.entry_class = tk.Entry(form_frame, width=25)
        self.entry_class.grid(row=1, column=3, pady=4)

        tk.Label(form_frame, text="Parent / Guardian Email:", bg="white").grid(
            row=2, column=0, sticky="w", pady=4
        )
        self.entry_parent_email = tk.Entry(form_frame, width=28)
        self.entry_parent_email.grid(row=2, column=1, padx=8, pady=4)

        tk.Button(
            form_frame,
            text="Save Student",
            command=self.save_student,
            bg="#16a34a",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=16,
            pady=5,
        ).grid(row=2, column=3, sticky="e", pady=8)

        self.stu_tree = self.create_tree(
            registration_tab,
            STUDENT_FIELDS,
            height=12,
            widths=(130, 130, 210, 130, 230),
        )

    @staticmethod
    def create_tree(parent, columns, height, widths):
        frame = tk.Frame(parent, bg="white")
        frame.pack(fill="both", expand=True, padx=8, pady=5)

        tree = ttk.Treeview(frame, columns=columns, show="headings", height=height)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)

        for column, width in zip(columns, widths):
            tree.heading(column, text=column.replace("_", " "))
            tree.column(column, width=width, anchor="center", minwidth=70)

        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        return tree

    def refresh_ports(self):
        selected = self.port_combo.get()
        ports = [port.device for port in serial.tools.list_ports.comports()]
        self.port_combo["values"] = ports

        if selected in ports:
            self.port_combo.set(selected)
        elif ports:
            self.port_combo.current(0)
        else:
            self.port_combo.set("")

    def toggle_connection(self):
        if self.running:
            self.disconnect()
            return

        port = self.port_combo.get().strip()
        if not port:
            messagebox.showwarning(
                "No Port", "Select an Arduino COM port first.", parent=self.root
            )
            return

        try:
            connection = serial.Serial(
                port,
                BAUD_RATE,
                timeout=SERIAL_TIMEOUT,
                write_timeout=1,
            )
        except (serial.SerialException, OSError) as exc:
            messagebox.showerror(
                "Connection Error",
                f"Could not open {port}:\n{exc}\n\n"
                "Close Arduino Serial Monitor/Serial Plotter and any other "
                "program using this port, then try again.",
                parent=self.root,
            )
            return

        self.ser = connection
        self.running = True
        self.stop_event.clear()
        self.connect_btn.config(text="Disconnect", bg="#dc2626")
        self.port_combo.config(state="disabled")
        self.status_label.config(text=f"● Connected ({port})", fg="#4ade80")
        self.live_msg.config(text="Listening for RFID cards...", fg="#0f172a")

        self.reader_thread = threading.Thread(
            target=self.read_serial_loop,
            args=(connection,),
            daemon=True,
        )
        self.reader_thread.start()

    def disconnect(self):
        self.stop_event.set()
        self.running = False
        connection = self.ser
        self.ser = None

        close_error = None
        if connection is not None and connection.is_open:
            try:
                connection.close()
            except (serial.SerialException, OSError) as exc:
                close_error = exc

        self.connect_btn.config(text="Connect", bg="#16a34a")
        self.port_combo.config(state="readonly")
        self.status_label.config(text="● Disconnected", fg="#f87171")

        if close_error:
            messagebox.showerror(
                "Disconnect Error", str(close_error), parent=self.root
            )

    def read_serial_loop(self, connection):
        try:
            time.sleep(ARDUINO_RESET_DELAY)
            if self.stop_event.is_set() or not connection.is_open:
                return

            connection.reset_input_buffer()
            while not self.stop_event.is_set():
                raw_line = connection.readline()
                if not raw_line:
                    continue
                line = raw_line.decode("utf-8", errors="replace").strip()
                if line.startswith("SCAN:"):
                    uid = line[len("SCAN:") :].strip().upper()
                    if uid:
                        self.root.after(0, self.process_card, uid)
        except (serial.SerialException, OSError) as exc:
            if not self.stop_event.is_set():
                self.root.after(0, self.handle_serial_error, connection, str(exc))

    def handle_serial_error(self, connection, error):
        if self.ser is not connection:
            return
        self.disconnect()
        self.live_msg.config(text="Arduino connection lost.", fg="#dc2626")
        messagebox.showerror(
            "Serial Connection Lost",
            f"The Arduino connection stopped:\n{error}",
            parent=self.root,
        )

    def load_students(self):
        students = {}
        with STUDENTS_FILE.open("r", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file):
                uid = (row.get("UID") or "").strip().upper()
                if uid:
                    row["UID"] = uid
                    students[uid] = row
        return students

    def has_checked_in_today(self, uid, today_str):
        normalized_uid = uid.strip().upper()
        with ATTENDANCE_FILE.open(
            "r", newline="", encoding="utf-8-sig"
        ) as file:
            return any(
                (row.get("UID") or "").strip().upper() == normalized_uid
                and row.get("Date") == today_str
                for row in csv.DictReader(file)
            )

    def send_parent_email(self, student, attendance_date, attendance_time):
        """Send an attendance email to the student's parent in a worker thread."""
        parent_email = (student.get("Parent_Email") or "").strip()
        if not parent_email:
            self.root.after(
                0,
                lambda: self.live_msg.config(
                    text=f"Attendance saved for {student['Full_Name']}; no parent email is registered.",
                    fg="#d97706",
                ),
            )
            return

        if (
            not EMAIL_ENABLED
            or not EMAIL_SENDER
            or not EMAIL_APP_PASSWORD
        ):
            self.root.after(
                0,
                lambda: self.live_msg.config(
                    text="Attendance saved, but email is not configured in the environment.",
                    fg="#d97706",
                ),
            )
            return

        message = EmailMessage()
        message["Subject"] = f"Student Attendance Notification - {student['Full_Name']}"
        message["From"] = f"{SCHOOL_NAME} <{EMAIL_SENDER}>"
        message["To"] = parent_email
        message.set_content(
            f"Dear Parent/Guardian,\n\n"
            f"This is an attendance notification from {SCHOOL_NAME}.\n\n"
            f"Your child has successfully checked in at school.\n\n"
            f"Student Name: {student['Full_Name']}\n"
            f"Student ID: {student['Student_ID']}\n"
            f"Class: {student['Class']}\n"
            f"Date: {attendance_date}\n"
            f"Check-in Time: {attendance_time}\n"
            f"Attendance Status: PRESENT\n\n"
            f"Regards,\n{SCHOOL_NAME} Attendance Office"
        )

        try:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20) as server:
                server.login(EMAIL_SENDER, EMAIL_APP_PASSWORD)
                server.send_message(message)

            self.root.after(
                0,
                lambda: self.live_msg.config(
                    text=f"Attendance saved and parent email sent for {student['Full_Name']}.",
                    fg="#15803d",
                ),
            )
        except (smtplib.SMTPException, OSError) as exc:
            # Attendance remains recorded even if email delivery fails.
            error_text = str(exc)[:180]
            self.root.after(
                0,
                lambda err=error_text: self.live_msg.config(
                    text=f"Attendance saved, but parent email failed: {err}",
                    fg="#dc2626",
                ),
            )

    def process_card(self, uid):
        self.latest_uid = uid
        self.last_scanned_uid.set(uid)

        try:
            students = self.load_students()
            today_str = datetime.now().strftime("%Y-%m-%d")
            student = students.get(uid)

            if student is None:
                self.live_msg.config(
                    text=f"UNREGISTERED CARD ({uid}) — register it on the "
                    "Register Students tab.",
                    fg="#dc2626",
                )
                self.send_to_arduino("ERR,Unregistered")
                return

            if self.has_checked_in_today(uid, today_str):
                self.live_msg.config(
                    text=f"DUPLICATE: {student['Full_Name']} already checked "
                    "in today.",
                    fg="#d97706",
                )
                self.send_to_arduino(f"DUP,{student['Full_Name']}")
                return

            now = datetime.now()
            with ATTENDANCE_FILE.open(
                "a", newline="", encoding="utf-8"
            ) as file:
                csv.writer(file).writerow(
                    [
                        today_str,
                        now.strftime("%H:%M:%S"),
                        uid,
                        student["Student_ID"],
                        student["Full_Name"],
                        student["Class"],
                        "PRESENT",
                    ]
                )

            self.live_msg.config(
                text=f"PRESENT: {student['Full_Name']} "
                f"({student['Student_ID']})",
                fg="#15803d",
            )
            self.send_to_arduino(f"OK,{student['Full_Name']}")
            self.refresh_tables()

            # Send the parent notification in the background so the UI
            # and RFID scanning can continue without waiting for SMTP.
            threading.Thread(
                target=self.send_parent_email,
                args=(student, today_str, now.strftime("%H:%M:%S")),
                daemon=True,
            ).start()
        except (OSError, csv.Error, KeyError, ValueError) as exc:
            self.live_msg.config(text="Could not process this card.", fg="#dc2626")
            self.send_to_arduino("ERR,Attendance Error")
            messagebox.showerror(
                "Attendance Error",
                f"Could not process card {uid}:\n{exc}",
                parent=self.root,
            )

    def send_to_arduino(self, message):
        connection = self.ser
        if connection is None or not connection.is_open:
            return

        try:
            with self.write_lock:
                connection.write((message + "\n").encode("utf-8"))
        except (serial.SerialException, OSError) as exc:
            self.handle_serial_error(connection, str(exc))

    def save_student(self):
        uid = self.latest_uid.strip().upper()
        student_id = self.entry_id.get().strip()
        full_name = self.entry_name.get().strip()
        student_class = self.entry_class.get().strip()
        parent_email = self.entry_parent_email.get().strip()

        if not uid:
            messagebox.showwarning(
                "Missing Card",
                "Tap an RFID card while connected before registering it.",
                parent=self.root,
            )
            return
        if not student_id or not full_name:
            messagebox.showwarning(
                "Missing Information",
                "Enter both Student ID and Full Name.",
                parent=self.root,
            )
            return

        if parent_email and ("@" not in parent_email or "." not in parent_email.split("@")[-1]):
            messagebox.showwarning(
                "Invalid Email",
                "Enter a valid parent/guardian email address, or leave it blank.",
                parent=self.root,
            )
            return

        try:
            students = self.load_students()
            if uid in students:
                messagebox.showerror(
                    "Already Registered",
                    f"Card {uid} is already assigned to "
                    f"{students[uid]['Full_Name']}.",
                    parent=self.root,
                )
                return

            with STUDENTS_FILE.open(
                "a", newline="", encoding="utf-8"
            ) as file:
                csv.writer(file).writerow(
                    [uid, student_id, full_name, student_class, parent_email]
                )
        except (OSError, csv.Error, KeyError, ValueError) as exc:
            messagebox.showerror(
                "Registration Error",
                f"Could not save this student:\n{exc}",
                parent=self.root,
            )
            return

        self.entry_id.delete(0, tk.END)
        self.entry_name.delete(0, tk.END)
        self.entry_class.delete(0, tk.END)
        self.entry_parent_email.delete(0, tk.END)
        self.live_msg.config(
            text=f"REGISTERED: {full_name} assigned to card {uid}. "
            "Tap the card again to record attendance.",
            fg="#15803d",
        )
        self.refresh_tables()

    def refresh_tables(self):
        try:
            with ATTENDANCE_FILE.open(
                "r", newline="", encoding="utf-8-sig"
            ) as file:
                attendance_rows = list(csv.DictReader(file))
            students = self.load_students()
        except (OSError, csv.Error, KeyError, ValueError) as exc:
            messagebox.showerror(
                "Refresh Error",
                f"Could not load attendance data:\n{exc}",
                parent=self.root,
            )
            return

        for item in self.att_tree.get_children():
            self.att_tree.delete(item)

        today_str = datetime.now().strftime("%Y-%m-%d")
        present_uids = {
            (row.get("UID") or "").strip().upper()
            for row in attendance_rows
            if row.get("Date") == today_str
            and row.get("Status") == "PRESENT"
        }
        for row in reversed(attendance_rows):
            self.att_tree.insert(
                "",
                "end",
                values=tuple(row.get(field, "") for field in ATTENDANCE_FIELDS),
            )
        self.count_label.config(text=f"Present Today: {len(present_uids)}")

        for item in self.stu_tree.get_children():
            self.stu_tree.delete(item)
        for uid in sorted(students):
            student = students[uid]
            self.stu_tree.insert(
                "",
                "end",
                values=tuple(student.get(field, "") for field in STUDENT_FIELDS),
            )

    def export_attendance(self):
        destination = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV file", "*.csv")],
            initialfile=f"attendance_{datetime.now().strftime('%Y-%m-%d')}.csv",
            parent=self.root,
        )
        if not destination:
            return

        destination_path = Path(destination).resolve()
        if destination_path == ATTENDANCE_FILE.resolve():
            messagebox.showwarning(
                "Choose Another File",
                "Choose a different file so the attendance log is not replaced.",
                parent=self.root,
            )
            return

        try:
            with ATTENDANCE_FILE.open(
                "r", newline="", encoding="utf-8-sig"
            ) as source:
                rows = list(csv.reader(source))
            with destination_path.open(
                "w", newline="", encoding="utf-8-sig"
            ) as output:
                csv.writer(output).writerows(rows)
        except (OSError, csv.Error) as exc:
            messagebox.showerror(
                "Export Error",
                f"Could not export attendance:\n{exc}",
                parent=self.root,
            )
            return

        messagebox.showinfo(
            "Exported",
            f"Attendance saved to:\n{destination_path}",
            parent=self.root,
        )

    def on_close(self):
        if self.running:
            self.disconnect()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = AttendanceApp(root)
    root.mainloop()

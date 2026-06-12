import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from PIL import Image, ImageTk, ImageDraw
import sqlite3
import random
import datetime
import threading
import os
import time

# Optional OpenCV (for webcam face capture)
try:
    import cv2
    OPENCV_AVAILABLE = True
except Exception:
    OPENCV_AVAILABLE = False

# --------- CONFIG & DB ----------
DB_FILE = "nanodoctor_app.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE,
                    password TEXT
                );""")
    c.execute("""CREATE TABLE IF NOT EXISTS patients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    age INTEGER,
                    gender TEXT
                );""")
    c.execute("""CREATE TABLE IF NOT EXISTS checkups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    patient_id INTEGER,
                    timestamp TEXT,
                    symptoms TEXT,
                    severity_score INTEGER,
                    diagnosis TEXT,
                    advice TEXT,
                    bp TEXT,
                    sugar TEXT,
                    biometric_notes TEXT,
                    FOREIGN KEY(patient_id) REFERENCES patients(id)
                );""")
    conn.commit()
    conn.close()

# --------- Symptom & Diagnosis Logic ----------
SYMPTOM_SET = [
    {"id": "fever", "label": "Fever", "severity": 2},
    {"id": "cough", "label": "Persistent Cough", "severity": 2},
    {"id": "headache", "label": "Headache", "severity": 1},
    {"id": "fatigue", "label": "Fatigue", "severity": 1},
    {"id": "breath", "label": "Shortness of Breath", "severity": 3},
    {"id": "chest", "label": "Chest Pain", "severity": 3},
    {"id": "nausea", "label": "Nausea", "severity": 1},
    {"id": "dizziness", "label": "Dizziness", "severity": 2}
]

def analyze_symptoms(selected_ids, bp_val=None, sugar_val=None):
    total = 0
    for s in SYMPTOM_SET:
        if s["id"] in selected_ids:
            total += s["severity"]
    # incorporate BP/Sugar heuristics
    if bp_val:
        try:
            systolic = int(bp_val.split("/")[0])
            if systolic >= 160:
                total += 3
            elif systolic >= 140:
                total += 2
        except:
            pass
    if sugar_val:
        try:
            sg = int(sugar_val)
            if sg >= 300:
                total += 3
            elif sg >= 200:
                total += 2
        except:
            pass

    if total <= 3:
        return ("Mild", "Rest, hydrate and monitor. Follow-up if worse.", total)
    elif total <= 6:
        return ("Moderate", "Recommend clinical visit and further tests.", total)
    else:
        return ("Severe", "Emergency: immediate medical attention recommended!", total)

# --------- NanoTech Avatar Utilities ----------
def create_avatar_image(size=300, speaking=False, scanning=False, particle_state=None):
    """
    Returns a PIL Image for the Nano Doctor avatar.
    - speaking: eyes brighter
    - scanning: show particles (list of tuples provided in particle_state)
    """
    w, h = size, size
    bg = (15, 23, 42, 0)
    img = Image.new("RGBA", (w, h), bg)
    draw = ImageDraw.Draw(img)

    # face circle
    face_box = [(30, 30), (w - 30, h - 30)]
    draw.ellipse(face_box, fill=(30, 41, 59), outline=(6, 182, 212), width=4)

    # eyes
    eye_color = (6, 182, 212) if not speaking else (34, 211, 238)
    ex1 = (w*0.33 - 10, h*0.33 - 10, w*0.33 + 10, h*0.33 + 10)
    ex2 = (w*0.67 - 10, h*0.33 - 10, w*0.67 + 10, h*0.33 + 10)
    draw.ellipse(ex1, fill=eye_color)
    draw.ellipse(ex2, fill=eye_color)

    # mouth (arc)
    draw.arc([ (w*0.32, h*0.5), (w*0.68, h*0.72) ], start=0, end=180, fill=(6,182,212), width=3)

    # scanning particles
    if scanning and particle_state:
        for (x, y, r) in particle_state:
            draw.ellipse([(x, y), (x + r, y + r)], fill=(34,211,238))

    # glowing rim
    # draw simpler glow: small circles near rim
    for i in range(0, 360, 40):
        pass  # minimalistic — keep performance fine

    return img

# --------- Main Application ----------
class NanoDoctorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("NanoTech — Doctor Application")
        self.root.geometry("1100x720")
        self.root.configure(bg="#081025")  # slightly darker
        self.current_user = None

        init_db()

        # avatar animation state
        self.avatar_size = 240
        self.speaking = False
        self.scanning = False
        self.particles = []
        self.particle_timer = 0
        self.avatar_imgtk = None
        self.avatar_canvas = None
        self.avatar_message_var = tk.StringVar(value="Hello, I am Dr. Nano. Ready to assist.")
        self.last_bp = None
        self.last_sugar = None

        # ttk style
        self.setup_styles()

        # show login
        self.create_login_screen()

        # start avatar animation loop (will be active once canvas exists)
        self.root.after(200, self.avatar_loop)

    def setup_styles(self):
        style = ttk.Style()
        # Use default theme but configure custom colors
        try:
            style.theme_use("clam")
        except:
            pass
        style.configure("TButton", padding=6, relief="flat", background="#0ea5a4", foreground="#081025")
        style.map("TButton", background=[("active", "#06b6d4")])

    # ---------------- Login / Register ----------------
    def create_login_screen(self):
        self.clear_window()
        frame = tk.Frame(self.root, bg="#081025")
        frame.pack(expand=True, fill="both")

        card = tk.Frame(frame, bg="#0f172a", bd=0, relief="flat")
        card.place(relx=0.5, rely=0.5, anchor="center", width=700, height=420)

        # Left: avatar panel
        left = tk.Frame(card, bg="#0f172a")
        left.place(x=10, y=10, width=320, height=400)

        # Avatar canvas
        self.avatar_canvas = tk.Canvas(left, width=self.avatar_size, height=self.avatar_size, bg="#0f172a", highlightthickness=0)
        self.avatar_canvas.place(x=10, y=10)
        self.update_avatar()  # draw initial

        # Message bubble
        msg = tk.Label(left, textvariable=self.avatar_message_var, bg="#0f172a", fg="#94a3b8", wraplength=280, justify="left")
        msg.place(x=10, y=270)

        # Right: login form
        right = tk.Frame(card, bg="#0f172a")
        right.place(x=340, y=10, width=340, height=400)

        tk.Label(right, text="NanoTech Doctor App", font=("Helvetica", 18, "bold"), fg="#06b6d4", bg="#0f172a").pack(pady=(10,5))
        tk.Label(right, text="Login or Register", fg="#94a3b8", bg="#0f172a").pack(pady=(0,10))

        tk.Label(right, text="Username:", fg="#e2e8f0", bg="#0f172a").pack(anchor="w", padx=20)
        self.login_user = tk.Entry(right, bg="#1e293b", fg="#e2e8f0", insertbackground="white")
        self.login_user.pack(padx=20, pady=5, fill="x")

        tk.Label(right, text="Password:", fg="#e2e8f0", bg="#0f172a").pack(anchor="w", padx=20)
        self.login_pass = tk.Entry(right, show="*", bg="#1e293b", fg="#e2e8f0", insertbackground="white")
        self.login_pass.pack(padx=20, pady=5, fill="x")

        btn_frame = tk.Frame(right, bg="#0f172a")
        btn_frame.pack(pady=15)
        b_login = tk.Button(btn_frame, text="Login", command=self.handle_login, bg="#06b6d4", fg="#0f172a")
        b_login.grid(row=0, column=0, padx=8)
        b_reg = tk.Button(btn_frame, text="Register", command=self.handle_register, bg="#0ea5a4", fg="#0f172a")
        b_reg.grid(row=0, column=1, padx=8)

        hint = tk.Label(right, text="(Demo credentials stored in local DB)", fg="#64748b", bg="#0f172a")
        hint.pack(pady=8)

    def handle_register(self):
        username = self.login_user.get().strip()
        password = self.login_pass.get().strip()
        if not username or not password:
            messagebox.showerror("Error", "Username & Password required")
            return
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        try:
            c.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, password))
            conn.commit()
            messagebox.showinfo("Success", "Registered. You can login now.")
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Username already exists.")
        finally:
            conn.close()

    def handle_login(self):
        username = self.login_user.get().strip()
        password = self.login_pass.get().strip()
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT id FROM users WHERE username=? AND password=?", (username, password))
        row = c.fetchone()
        conn.close()
        if row:
            self.current_user = {"id": row[0], "username": username}
            self.avatar_message_var.set(f"Welcome, Dr. {username}. Dashboard ready.")
            self.create_dashboard()
        else:
            messagebox.showerror("Error", "Invalid credentials")

    # ---------------- Dashboard ----------------
    def create_dashboard(self):
        self.clear_window()
        top = tk.Frame(self.root, bg="#081025")
        top.pack(fill="x", pady=10)
        tk.Label(top, text=f"Welcome, {self.current_user['username']}", fg="#e2e8f0", bg="#081025", font=("Helvetica", 12)).pack(side="left", padx=12)
        tk.Button(top, text="New Checkup", command=self.create_patient_registration, bg="#06b6d4").pack(side="right", padx=10)
        tk.Button(top, text="Patient History", command=self.create_history_screen, bg="#94a3b8").pack(side="right", padx=10)
        tk.Button(top, text="Logout", command=self.logout, bg="#ef4444").pack(side="right", padx=10)

        # center content with avatar and welcome card
        center = tk.Frame(self.root, bg="#081025")
        center.pack(expand=True, fill="both")
        card = tk.Frame(center, bg="#0f172a")
        card.place(relx=0.5, rely=0.5, anchor="center", width=980, height=520)

        # left: big avatar + status
        left = tk.Frame(card, bg="#0f172a")
        left.place(x=10, y=10, width=360, height=500)
        self.avatar_canvas = tk.Canvas(left, width=320, height=320, bg="#0f172a", highlightthickness=0)
        self.avatar_canvas.place(x=20, y=10)
        self.update_avatar()
        tk.Label(left, textvariable=self.avatar_message_var, fg="#94a3b8", bg="#0f172a", wraplength=320).place(x=20, y=340)

        # right: quick actions
        right = tk.Frame(card, bg="#0f172a")
        right.place(x=380, y=10, width=580, height=500)
        tk.Label(right, text="NanoTech Virtual Doctor Dashboard", fg="#06b6d4", bg="#0f172a", font=("Helvetica", 16, "bold")).pack(pady=10)
        tk.Label(right, text="Quick Actions", fg="#94a3b8", bg="#0f172a").pack()

        tools = tk.Frame(right, bg="#0f172a")
        tools.pack(pady=20)

        tk.Button(tools, text="Start New Checkup", command=self.create_patient_registration, width=20, bg="#06b6d4").grid(row=0, column=0, padx=10, pady=8)
        tk.Button(tools, text="Open Patient History", command=self.create_history_screen, width=20, bg="#94a3b8").grid(row=0, column=1, padx=10, pady=8)
        tk.Button(tools, text="Simulate Emergency (Demo)", command=self.simulate_emergency, width=20, bg="#ef4444").grid(row=1, column=0, padx=10, pady=8)

    def logout(self):
        self.current_user = None
        self.create_login_screen()

    # ---------------- Patient Registration & Tools ----------------
    def create_patient_registration(self):
        self.clear_window()
        header = tk.Label(self.root, text="Patient Registration / New Checkup", fg="#06b6d4", bg="#081025", font=("Helvetica", 18, "bold"))
        header.pack(pady=10)

        container = tk.Frame(self.root, bg="#081025")
        container.pack(pady=5)

        left = tk.Frame(container, bg="#081025")
        left.grid(row=0, column=0, padx=20)
        right = tk.Frame(container, bg="#081025")
        right.grid(row=0, column=1, padx=20)

        # left: form + start
        tk.Label(left, text="Full Name:", fg="#e2e8f0", bg="#081025").pack(anchor="w")
        self.p_name = tk.Entry(left, bg="#1e293b", fg="#e2e8f0")
        self.p_name.pack(pady=5, fill="x")

        tk.Label(left, text="Age:", fg="#e2e8f0", bg="#081025").pack(anchor="w")
        self.p_age = tk.Entry(left, bg="#1e293b", fg="#e2e8f0")
        self.p_age.pack(pady=5, fill="x")

        tk.Label(left, text="Gender:", fg="#e2e8f0", bg="#081025").pack(anchor="w")
        self.p_gender = tk.StringVar(value="male")
        tk.Radiobutton(left, text="Male", variable=self.p_gender, value="male", bg="#081025", fg="#e2e8f0").pack(anchor="w")
        tk.Radiobutton(left, text="Female", variable=self.p_gender, value="female", bg="#081025", fg="#e2e8f0").pack(anchor="w")
        tk.Radiobutton(left, text="Other", variable=self.p_gender, value="other", bg="#081025", fg="#e2e8f0").pack(anchor="w")

        tk.Button(left, text="Save Patient", bg="#06b6d4", command=self.save_patient).pack(pady=8, fill="x")
        tk.Button(left, text="Start Checkup Now", bg="#22c55e", command=self.start_checkup).pack(pady=6, fill="x")

        # right: avatar + biometric tools
        avatar_card = tk.Frame(right, bg="#0f172a")
        avatar_card.pack(pady=5)
        # avatar small
        self.avatar_canvas = tk.Canvas(avatar_card, width=200, height=200, bg="#0f172a", highlightthickness=0)
        self.avatar_canvas.pack(padx=10, pady=6)
        self.update_avatar()

        tk.Label(avatar_card, textvariable=self.avatar_message_var, bg="#0f172a", fg="#94a3b8", wraplength=200).pack()

        tools = tk.Frame(right, bg="#081025")
        tools.pack(pady=10)
        tk.Button(tools, text="Face Scan (Webcam)", command=self.face_scan, bg="#0ea5a4").pack(pady=4, fill="x")
        tk.Button(tools, text="Fingerprint (Simulate)", command=self.simulate_fingerprint, bg="#60a5fa").pack(pady=4, fill="x")
        tk.Button(tools, text="Iris (Simulate)", command=self.simulate_iris, bg="#a78bfa").pack(pady=4, fill="x")
        tk.Label(right, text="BP / Sugar", fg="#06b6d4", bg="#081025").pack(pady=(10,2))
        tk.Button(right, text="Measure (Simulate)", command=self.simulate_bp_sugar, bg="#f59e0b").pack(pady=4, fill="x")
        tk.Button(right, text="Manual Entry", command=self.manual_bp_sugar_entry, bg="#06b6d4").pack(pady=4, fill="x")

        tk.Button(self.root, text="Back to Dashboard", command=self.create_dashboard, bg="#94a3b8").pack(pady=12)

    def save_patient(self):
        name = self.p_name.get().strip()
        age = self.p_age.get().strip()
        gender = self.p_gender.get()
        if not name or not age:
            messagebox.showerror("Error", "Please enter name & age.")
            return
        try:
            age_i = int(age)
        except:
            messagebox.showerror("Error", "Enter valid age.")
            return
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("INSERT INTO patients (name, age, gender) VALUES (?, ?, ?)", (name, age_i, gender))
        conn.commit()
        conn.close()
        messagebox.showinfo("Saved", "Patient saved to database.")
        self.avatar_message_var.set("Patient registered. Ready for biometric scan.")

    # ---------------- Biometric / BP / Sugar ----------------
    def face_scan(self):
        if not OPENCV_AVAILABLE:
            messagebox.showwarning("OpenCV not installed", "Face scan requires OpenCV. Using simulation.")
            self.simulate_face()
            return
        # run capturing in thread
        threading.Thread(target=self._face_scan_thread, daemon=True).start()

    def _face_scan_thread(self):
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            messagebox.showerror("Camera Error", "Cannot access webcam. Using simulation.")
            self.simulate_face()
            return

        messagebox.showinfo("Face Scan", "Press 's' to capture face, 'q' to quit.")
        face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        captured = False
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, 1.3, 5)
            for (x, y, w, h) in faces:
                cv2.rectangle(frame, (x, y), (x+w, y+h), (0,255,0), 2)
            cv2.imshow("Face Scan - Press s to capture", frame)
            k = cv2.waitKey(1)
            if k & 0xFF == ord('s'):
                if len(faces) > 0:
                    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                    filename = f"face_{ts}.png"
                    cv2.imwrite(filename, frame)
                    messagebox.showinfo("Captured", f"Face captured and saved: {filename}")
                    captured = True
                    break
                else:
                    messagebox.showwarning("No Face", "No face detected. Try again.")
            if k & 0xFF == ord('q'):
                break
        cap.release()
        cv2.destroyAllWindows()
        if not captured:
            self.simulate_face()
        else:
            self.avatar_message_var.set("Face captured. Biometrics stored (demo).")

    def simulate_face(self):
        note = "Face biometrics: simulated match confidence 92%."
        messagebox.showinfo("Simulated Face Scan", note)
        self.avatar_message_var.set("Face scan complete (simulation).")

    def simulate_fingerprint(self):
        note = f"Fingerprint simulated. Match confidence: {random.randint(70, 99)}%."
        messagebox.showinfo("Fingerprint Scan", note)
        self.avatar_message_var.set("Fingerprint match (simulated).")

    def simulate_iris(self):
        note = f"Iris simulated. Match confidence: {random.randint(65, 98)}%."
        messagebox.showinfo("Iris Scan", note)
        self.avatar_message_var.set("Iris scan completed (simulated).")

    def simulate_bp_sugar(self):
        sbp = random.randint(100, 170)
        dbp = random.randint(60, 110)
        sugar = random.randint(80, 320)
        self.last_bp = f"{sbp}/{dbp}"
        self.last_sugar = str(sugar)
        messagebox.showinfo("BP & Sugar (Simulated)", f"BP: {self.last_bp}\nSugar: {self.last_sugar} mg/dL")
        self.avatar_message_var.set("BP & Sugar measured (simulated).")

    def manual_bp_sugar_entry(self):
        def submit():
            bpv = e_bp.get().strip()
            sgv = e_sugar.get().strip()
            if not bpv or not sgv:
                messagebox.showerror("Error", "Enter both values")
                return
            self.last_bp = bpv
            self.last_sugar = sgv
            top.destroy()
            messagebox.showinfo("Saved", "Manual BP & Sugar saved for this session.")
            self.avatar_message_var.set("Manual BP & Sugar saved.")
        top = tk.Toplevel(self.root)
        top.grab_set()
        top.title("Manual BP / Sugar Entry")
        tk.Label(top, text="BP (systolic/diastolic):").pack()
        e_bp = tk.Entry(top)
        e_bp.pack()
        tk.Label(top, text="Sugar (mg/dL):").pack()
        e_sugar = tk.Entry(top)
        e_sugar.pack()
        tk.Button(top, text="Submit", command=submit).pack(pady=5)

    # ---------------- Symptoms -> Analyze ----------------
    def start_checkup(self):
        name = self.p_name.get().strip()
        age = self.p_age.get().strip()
        if not name or not age:
            messagebox.showerror("Error", "Please enter patient name & age first (or save patient).")
            return
        try:
            int(age)
        except:
            messagebox.showerror("Error", "Enter valid age.")
            return
        # set avatar speaking state then move to symptoms
        self.avatar_message_var.set("Please select symptoms. Initiating nanobot analysis when ready.")
        self.speaking = True
        # after short speaking, go to symptoms
        self.root.after(1200, lambda: (setattr(self, "speaking", False), self.show_symptoms_screen()))

    def show_symptoms_screen(self):
        self.clear_window()
        tk.Label(self.root, text="Symptom Analysis", font=("Helvetica", 18, "bold"), fg="#06b6d4", bg="#081025").pack(pady=10)
        container = tk.Frame(self.root, bg="#081025")
        container.pack(pady=10)
        left = tk.Frame(container, bg="#081025")
        left.grid(row=0, column=0, padx=20)
        right = tk.Frame(container, bg="#081025")
        right.grid(row=0, column=1, padx=20)
        tk.Label(left, text="Select symptoms:", fg="#e2e8f0", bg="#081025").pack(anchor="w")
        self.symptom_vars = []
        for s in SYMPTOM_SET:
            var = tk.IntVar()
            cb = tk.Checkbutton(left, text=s["label"], variable=var, bg="#081025", fg="#e2e8f0")
            cb.pack(anchor="w")
            self.symptom_vars.append((s["id"], var))
        bp_text = getattr(self, "last_bp", "Not measured")
        sugar_text = getattr(self, "last_sugar", "Not measured")
        tk.Label(right, text=f"BP: {bp_text}", fg="#e2e8f0", bg="#081025").pack(anchor="w", pady=5)
        tk.Label(right, text=f"Sugar: {sugar_text}", fg="#e2e8f0", bg="#081025").pack(anchor="w", pady=5)
        tk.Button(self.root, text="Analyze & Diagnose", command=self.run_analysis, bg="#06b6d4").pack(pady=10)
        tk.Button(self.root, text="Cancel", command=self.create_dashboard, bg="#ef4444").pack()

    def run_analysis(self):
        selected = [sid for sid, var in self.symptom_vars if var.get() == 1]
        if not selected:
            messagebox.showerror("Error", "Select at least one symptom.")
            return
        self.scanning = True
        self.avatar_message_var.set("Initiating deep tissue scan with nanobots...")
        # simulate scanning time with animation, then analyze
        self.root.after(2500, lambda: self._finish_analysis(selected))

    def _finish_analysis(self, selected):
        self.scanning = False
        bp_val = getattr(self, "last_bp", None)
        sugar_val = getattr(self, "last_sugar", None)
        diagnosis, advice, score = analyze_symptoms(selected, bp_val, sugar_val)
        self.avatar_message_var.set("Diagnosis complete. See results.")
        self.show_results_screen(selected, diagnosis, advice, score, bp_val, sugar_val)

    def show_results_screen(self, selected_ids, diagnosis, advice, score, bp_val, sugar_val):
        self.clear_window()
        tk.Label(self.root, text="Diagnosis Results", font=("Helvetica", 18, "bold"), fg="#06b6d4", bg="#081025").pack(pady=10)
        container = tk.Frame(self.root, bg="#081025")
        container.pack(pady=10)
        left = tk.Frame(container, bg="#081025")
        left.grid(row=0, column=0, padx=20)
        right = tk.Frame(container, bg="#081025")
        right.grid(row=0, column=1, padx=20)

        # color by severity
        color = "#10b981" if diagnosis == "Mild" else ("#f59e0b" if diagnosis == "Moderate" else "#ef4444")
        tk.Label(left, text=f"Condition: {diagnosis}", font=("Helvetica", 14, "bold"), fg=color, bg="#081025").pack(pady=5)
        tk.Label(left, text=f"Advice: {advice}", fg="#e2e8f0", bg="#081025", wraplength=400, justify="left").pack(pady=5)
        tk.Label(left, text=f"Severity Score: {score}", fg="#e2e8f0", bg="#081025").pack(pady=5)

        tk.Label(right, text="Detected Biomarkers / Symptoms:", fg="#06b6d4", bg="#081025").pack(anchor="w")
        for sid in selected_ids:
            label = next((s["label"] for s in SYMPTOM_SET if s["id"] == sid), sid)
            tk.Label(right, text=f"- {label}", fg="#e2e8f0", bg="#081025").pack(anchor="w")
        tk.Label(right, text=f"BP: {bp_val or 'Not measured'}", fg="#e2e8f0", bg="#081025").pack(anchor="w", pady=2)
        tk.Label(right, text=f"Sugar: {sugar_val or 'Not measured'}", fg="#e2e8f0", bg="#081025").pack(anchor="w", pady=2)

        btn_frame = tk.Frame(self.root, bg="#081025")
        btn_frame.pack(pady=15)
        tk.Button(btn_frame, text="Save Checkup", bg="#22c55e", command=lambda: self.save_checkup(selected_ids, diagnosis, advice, score, bp_val, sugar_val)).pack(side="left", padx=5)
        tk.Button(btn_frame, text="Export Report", bg="#06b6d4", command=lambda: self.export_report(selected_ids, diagnosis, advice, score, bp_val, sugar_val)).pack(side="left", padx=5)
        tk.Button(btn_frame, text="Back to Dashboard", bg="#94a3b8", command=self.create_dashboard).pack(side="left", padx=5)

    def save_checkup(self, selected_ids, diagnosis, advice, score, bp_val, sugar_val):
        name = self.p_name.get().strip()
        age = int(self.p_age.get().strip()) if self.p_age.get().strip().isdigit() else None
        gender = self.p_gender.get()
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT id FROM patients WHERE name=? AND age=? AND gender=?", (name, age, gender))
        row = c.fetchone()
        if row:
            pid = row[0]
        else:
            c.execute("INSERT INTO patients (name, age, gender) VALUES (?, ?, ?)", (name, age, gender))
            pid = c.lastrowid
        timestamp = datetime.datetime.now().isoformat()
        symptoms_text = ", ".join(selected_ids)
        biometric_notes = f"BP:{bp_val}, Sugar:{sugar_val}"
        c.execute("""INSERT INTO checkups (patient_id, timestamp, symptoms, severity_score, diagnosis, advice, bp, sugar, biometric_notes)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                  (pid, timestamp, symptoms_text, score, diagnosis, advice, bp_val or "", sugar_val or "", biometric_notes))
        conn.commit()
        conn.close()
        messagebox.showinfo("Saved", "Checkup saved to history.")
        self.avatar_message_var.set("Checkup saved. Patient dossier updated.")

    def export_report(self, selected_ids, diagnosis, advice, score, bp_val, sugar_val):
        patient = self.p_name.get().strip()
        age = self.p_age.get().strip()
        gender = self.p_gender.get()
        ts = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        filename = filedialog.asksaveasfilename(defaultextension=".txt", initialfile=f"report_{patient}_{ts}.txt")
        if not filename:
            return
        with open(filename, "w", encoding="utf-8") as f:
            f.write("NanoTech Virtual Doctor - Report\n")
            f.write(f"Patient: {patient}\nAge: {age}\nGender: {gender}\n")
            f.write(f"Timestamp: {datetime.datetime.now().isoformat()}\n\n")
            f.write("Symptoms:\n")
            for sid in selected_ids:
                label = next((s["label"] for s in SYMPTOM_SET if s["id"] == sid), sid)
                f.write(f"- {label}\n")
            f.write(f"\nBP: {bp_val or 'Not measured'}\nSugar: {sugar_val or 'Not measured'}\n\n")
            f.write(f"Diagnosis: {diagnosis}\nSeverity Score: {score}\nAdvice: {advice}\n")
        messagebox.showinfo("Exported", f"Report saved: {filename}")
        self.avatar_message_var.set("Report exported.")

    # ---------------- History ----------------
    def create_history_screen(self):
        self.clear_window()
        header = tk.Label(self.root, text="Patient Checkup History", font=("Helvetica", 18, "bold"), fg="#06b6d4", bg="#081025")
        header.pack(pady=10)
        frame = tk.Frame(self.root, bg="#081025")
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        cols = ("id", "patient", "timestamp", "diagnosis", "score")
        tree = ttk.Treeview(frame, columns=cols, show="headings")
        for c in cols:
            tree.heading(c, text=c.title())
        tree.pack(fill="both", expand=True)
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("""SELECT ch.id, p.name, ch.timestamp, ch.diagnosis, ch.severity_score
                     FROM checkups ch JOIN patients p ON ch.patient_id = p.id
                     ORDER BY ch.timestamp DESC""")
        for row in c.fetchall():
            tree.insert("", "end", values=row)
        conn.close()
        btn_frame = tk.Frame(self.root, bg="#081025")
        btn_frame.pack(pady=10)
        tk.Button(btn_frame, text="View Selected", command=lambda: self.view_selected_checkup(tree), bg="#06b6d4").pack(side="left", padx=5)
        tk.Button(btn_frame, text="Back", command=self.create_dashboard, bg="#94a3b8").pack(side="left", padx=5)

    def view_selected_checkup(self, tree):
        sel = tree.selection()
        if not sel:
            messagebox.showerror("Error", "Select a checkup")
            return
        item = tree.item(sel[0])
        cid = item["values"][0]
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT p.name, p.age, p.gender, ch.timestamp, ch.symptoms, ch.diagnosis, ch.advice, ch.bp, ch.sugar FROM checkups ch JOIN patients p ON ch.patient_id = p.id WHERE ch.id=?", (cid,))
        row = c.fetchone()
        conn.close()
        if not row:
            messagebox.showerror("Error", "Record not found")
            return
        name, age, gender, ts, symptoms, diagnosis, advice, bp, sugar = row
        info = f"Patient: {name}\nAge: {age}\nGender: {gender}\nTimestamp: {ts}\nSymptoms: {symptoms}\nBP: {bp}\nSugar: {sugar}\nDiagnosis: {diagnosis}\nAdvice: {advice}"
        top = tk.Toplevel(self.root)
        top.title("Checkup Details")
        tk.Label(top, text=info, justify="left").pack(padx=10, pady=10)

    # ---------------- Utility / avatar loop ----------------
    def clear_window(self):
        for widget in self.root.winfo_children():
            widget.destroy()

    def update_avatar(self):
        # Prepare particles if scanning
        if self.scanning:
            # create random particles around face area
            self.particles = []
            for _ in range(18):
                x = random.randint(60, self.avatar_size - 40)
                y = random.randint(60, self.avatar_size - 40)
                r = random.randint(2, 6)
                self.particles.append((x, y, r))
        img = create_avatar_image(size=self.avatar_size, speaking=self.speaking, scanning=self.scanning, particle_state=self.particles)
        self.avatar_imgtk = ImageTk.PhotoImage(img)
        if self.avatar_canvas:
            self.avatar_canvas.delete("all")
            self.avatar_canvas.create_image(0, 0, anchor="nw", image=self.avatar_imgtk)

    def avatar_loop(self):
        # toggle speaking glow slightly
        if self.speaking:
            # alternate speaking highlight
            self.speaking = not self.speaking  # small blink effect
        # animate scanning particles
        if self.scanning:
            # move particles slightly
            newp = []
            for x, y, r in self.particles:
                nx = x + random.randint(-3, 3)
                ny = y + random.randint(-3, 3)
                newp.append((max(10, min(nx, self.avatar_size-10)), max(10, min(ny, self.avatar_size-10)), r))
            self.particles = newp
        # refresh avatar if canvas exists
        if self.avatar_canvas:
            self.update_avatar()
        # schedule next frame
        self.root.after(140, self.avatar_loop)

    def simulate_emergency(self):
        self.scanning = True
        self.avatar_message_var.set("Emergency Protocol: Activating nanobots and alerting response.")
        self.root.after(3000, lambda: (setattr(self, "scanning", False), self.avatar_message_var.set("Emergency handled (simulation).")))

# --------- Run App ----------
if __name__ == "__main__":
    root = tk.Tk()
    app = NanoDoctorApp(root)
    root.mainloop()

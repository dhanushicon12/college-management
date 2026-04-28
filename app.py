from flask import Flask, render_template, request, redirect, session, send_file
import sqlite3
from functools import wraps
from datetime import datetime
from fpdf import FPDF
import csv

app = Flask(__name__)
app.secret_key = "attendance_secret"

# ---------------- DB ----------------
def db():
    return sqlite3.connect(
        "database.db",
        timeout=10,
        check_same_thread=False
    )

# ---------------- AUTH ----------------
def login_required(role):
    def wrapper(fn):
        @wraps(fn)
        def decorated(*args, **kwargs):
            if session.get("role") != role:
                return redirect("/")
            return fn(*args, **kwargs)
        return decorated
    return wrapper

# ---------------- LOGIN ----------------
@app.route("/", methods=["GET","POST"])
def login():
    if request.method == "POST":
        con = db(); cur = con.cursor()
        cur.execute("SELECT * FROM users WHERE username=? AND password=?",
                    (request.form["username"], request.form["password"]))
        user = cur.fetchone()

        if user and user[5] == 1:
            session["user"] = user[1]
            session["role"] = user[4]

            if user[4] == "student":
                cur.execute(
                    "INSERT INTO student_sessions(student, login_time) VALUES (?,?)",
                    (user[1], datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                )
                session["sid"] = cur.lastrowid

            con.commit(); con.close()
            return redirect(f"/{user[4]}")

        return "❌ Invalid login or not approved"
    return render_template("login.html")

# ---------------- LOGOUT ----------------
@app.route("/logout")
def logout():
    if session.get("role") == "student":
        con = db(); cur = con.cursor()
        cur.execute(
            "UPDATE student_sessions SET logout_time=? WHERE id=?",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), session.get("sid"))
        )
        con.commit(); con.close()

    session.clear()
    return redirect("/")

# ---------------- REGISTER ----------------
@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        try:
            con = db(); cur = con.cursor()
            cur.execute(
                "INSERT INTO users VALUES(NULL,?,?,?,?,0)",
                (request.form["name"], request.form["username"],
                 request.form["password"], request.form["role"])
            )
            con.commit(); con.close()
            return "✅ Registered. Wait for admin approval."
        except:
            return "❌ Username exists"
    return render_template("register.html")

# ---------------- ADMIN ----------------
@app.route("/admin")
@login_required("admin")
def admin():
    search = request.args.get("search", "")
    role = request.args.get("role", "")
    status = request.args.get("status", "")

    con = db()
    cur = con.cursor()

    query = "SELECT * FROM users WHERE 1=1"
    params = []

    if search:
        query += " AND (name LIKE ? OR username LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])

    if role:
        query += " AND role=?"
        params.append(role)

    if status:
        query += " AND approved=?"
        params.append(status)

    cur.execute(query, params)
    users = cur.fetchall()

    cur.execute("SELECT * FROM attendance")
    attendance = cur.fetchall()

    cur.execute("SELECT * FROM student_sessions")
    sessions = cur.fetchall()

    con.close()

    return render_template(
        "admin.html",
        users=users,
        attendance=attendance,
        sessions=sessions,
        search=search,
        role=role,
        status=status
    )


# ---------------- ADD USER (ADMIN) ----------------
@app.route("/add_user", methods=["POST"])
@login_required("admin")
def add_user():
    name     = request.form.get("name", "").strip()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()
    role     = request.form.get("role", "").strip()

    if not all([name, username, password, role]):
        return "❌ All fields are required. <a href='/admin'>Go back</a>"

    try:
        con = db()
        cur = con.cursor()
        cur.execute("""
            INSERT INTO users (name, username, password, role, approved)
            VALUES (?, ?, ?, ?, 1)
        """, (name, username, password, role))
        con.commit()
        con.close()
        return redirect("/admin")

    except sqlite3.IntegrityError:
        return "❌ Username already exists. <a href='/admin'>Go back</a>"
    except Exception as e:
        return f"❌ Unexpected error: {str(e)} <a href='/admin'>Go back</a>"


# ---------------- APPROVE / REJECT ----------------
@app.route("/approve_user", methods=["POST"])
@login_required("admin")
def approve_user():
    with db() as con:
        cur = con.cursor()
        cur.execute("UPDATE users SET approved=1 WHERE id=?",
                    (request.form["user_id"],))
    return redirect("/admin")


@app.route("/reject_user", methods=["POST"])
@login_required("admin")
def reject_user():
    with db() as con:
        cur = con.cursor()
        cur.execute("DELETE FROM users WHERE id=?",
                    (request.form["user_id"],))
    return redirect("/admin")


# ---------------- TEACHER ----------------
@app.route("/teacher")
@login_required("teacher")
def teacher():
    con = db(); cur = con.cursor()
    cur.execute("SELECT name FROM users WHERE role='student' AND approved=1")
    students = cur.fetchall()
    con.close()
    return render_template("teacher.html", students=students)

@app.route("/mark", methods=["POST"])
@login_required("teacher")
def mark():
    con = db(); cur = con.cursor()
    cur.execute(
        "INSERT INTO attendance(student,date,status,teacher) VALUES (?,?,?,?)",
        (request.form["student"], request.form["date"],
         request.form["status"], session["user"])
    )
    con.commit(); con.close()
    return redirect("/teacher")
# ---------------- VIEW ATTENDANCE (TEACHER) ----------------
@app.route("/teacher_attendance")
@login_required("teacher")
def teacher_attendance():
    con = db()
    cur = con.cursor()

    cur.execute("""
        SELECT student, date, status, teacher
        FROM attendance
        ORDER BY date DESC
    """)
    attendance = cur.fetchall()

    con.close()
    return render_template("teacher_attendance.html", attendance=attendance)

# ---------------- STUDENT ----------------
@app.route("/student")
@login_required("student")
def student():
    con = db(); cur = con.cursor()
    cur.execute("SELECT date,status,teacher FROM attendance WHERE student=?",
                (session["user"],))
    attendance = cur.fetchall()

    cur.execute("SELECT login_time,logout_time FROM student_sessions WHERE student=?",
                (session["user"],))
    sessions = cur.fetchall()

    con.close()
    return render_template("student.html",
                           attendance=attendance,
                           sessions=sessions)

# ---------------- EXPORT CSV ----------------
@app.route("/export/csv")
@login_required("admin")
def export_csv():
    con = db(); cur = con.cursor()
    cur.execute("SELECT * FROM attendance")
    data = cur.fetchall(); con.close()

    with open("attendance.csv","w",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["ID","Student","Date","Status","Teacher"])
        writer.writerows(data)

    return send_file("attendance.csv", as_attachment=True)

# ---------------- EXPORT PDF ----------------
@app.route("/export/pdf")
@login_required("admin")
def export_pdf():
    con = db()
    cur = con.cursor()
    cur.execute("SELECT student, date, status, teacher FROM attendance")
    records = cur.fetchall()
    con.close()

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title
    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 10, "Attendance Report", ln=True, align="C")
    pdf.ln(8)

    # Table Header
    pdf.set_font("Arial", "B", 11)
    pdf.cell(45, 8, "Student", 1)
    pdf.cell(35, 8, "Date", 1)
    pdf.cell(35, 8, "Status", 1)
    pdf.cell(45, 8, "Teacher", 1)
    pdf.ln()

    # Table Data
    pdf.set_font("Arial", "", 10)
    for row in records:
        pdf.cell(45, 8, row[0], 1)
        pdf.cell(35, 8, row[1], 1)
        pdf.cell(35, 8, row[2], 1)
        pdf.cell(45, 8, row[3], 1)
        pdf.ln()

    file_name = "attendance_report.pdf"
    pdf.output(file_name)

    return send_file(file_name, as_attachment=True)

# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(debug=True)

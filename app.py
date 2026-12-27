from flask import Flask, render_template, request, redirect, url_for, session
import sqlite3
import secrets
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import csv
import io
from flask import Response

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)

def create_table():
    conn = sqlite3.connect("helpdesk.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

create_table()
def create_ticket_table():
    conn = sqlite3.connect("helpdesk.db")
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            priority TEXT NOT NULL,
            status TEXT DEFAULT 'Open',
            admin_reply TEXT,
            created_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("PRAGMA table_info(tickets)")
    columns = [column[1] for column in cursor.fetchall()]

    if "admin_reply" not in columns:
        cursor.execute(
            "ALTER TABLE tickets ADD COLUMN admin_reply TEXT"
        ) 
    if "created_at" not in columns:
        cursor.execute(
            "ALTER TABLE tickets ADD COLUMN created_at TEXT"
        )

    if "reply_read" not in columns:
        cursor.execute(
            "ALTER TABLE tickets ADD COLUMN reply_read INTEGER DEFAULT 1"
        )
    conn.commit()
    conn.close()
create_ticket_table()

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    message = ""

    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = generate_password_hash(request.form["password"])

        conn = sqlite3.connect("helpdesk.db")
        try:
            conn.execute(
                "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
                (name, email, password)
            )
            conn.commit()
            message = "Registration successful!"
        except sqlite3.IntegrityError:
            message = "Email already registered."
        finally:
            conn.close()

    return render_template("register.html", message=message)

@app.route("/login", methods=["GET", "POST"])
def login():
    message = ""

    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = sqlite3.connect("helpdesk.db")
        user = conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user[3], password):
            session["user_id"] = user[0]
            session["name"] = user[1]
            return redirect(url_for("dashboard"))

        message = "Invalid email or password."

    return render_template("login.html", message=message)

@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = sqlite3.connect("helpdesk.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE user_id = ?
        AND reply_read = 0
        AND admin_reply IS NOT NULL
        AND admin_reply != ''
    """, (session["user_id"],))

    unread_count = cursor.fetchone()[0]

    conn.close()

    return render_template(
        "dashboard.html",
        name=session["name"],
        unread_count=unread_count
    )

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))
    
@app.route("/create_ticket", methods=["GET", "POST"])
def create_ticket():

    if "user_id" not in session:
        return redirect(url_for("login"))

    message = ""

    if request.method == "POST":

        title = request.form["title"]
        description = request.form["description"]
        priority = request.form["priority"]

        conn = sqlite3.connect("helpdesk.db")

        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn.execute("""
            INSERT INTO tickets
            (user_id, title, description, priority, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (
            session["user_id"],
            title,
            description,
            priority,
            created_at
        ))

        conn.commit()
        conn.close()

        message = "Ticket created successfully!"

    return render_template(
        "create_ticket.html",
        message=message
    )
@app.route('/my_tickets')
def my_tickets():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect('helpdesk.db')
    conn.row_factory = sqlite3.Row

    # Mark this user's admin replies as read
    conn.execute("""
        UPDATE tickets
        SET reply_read = 1
        WHERE user_id = ? AND reply_read = 0
    """, (session['user_id'],))

    conn.commit()

    tickets = conn.execute(
        'SELECT * FROM tickets WHERE user_id = ?',
        (session['user_id'],)
    ).fetchall()

    conn.close()

    return render_template('my_tickets.html', tickets=tickets)
@app.route('/admin_dashboard')
def admin_dashboard():

    if session.get('role') != 'admin':
        return redirect(url_for('login'))

    date_filter = request.args.get('date_filter', 'all')

    conn = sqlite3.connect('helpdesk.db')
    conn.row_factory = sqlite3.Row

    if date_filter == 'today':
        tickets = conn.execute("""
            SELECT * FROM tickets
            WHERE date(created_at) = date('now', 'localtime')
            ORDER BY id DESC
        """).fetchall()

    elif date_filter == 'week':
        tickets = conn.execute("""
            SELECT * FROM tickets
            WHERE date(created_at) BETWEEN
            date('now', 'localtime', '-6 days')
            AND date('now', 'localtime')
            ORDER BY id DESC
        """).fetchall()

    elif date_filter == 'month':
        tickets = conn.execute("""
            SELECT * FROM tickets
            WHERE date(created_at) BETWEEN
            date('now', 'localtime', '-29 days')
            AND date('now', 'localtime')
            ORDER BY id DESC
        """).fetchall()

    else:
        tickets = conn.execute("""
            SELECT * FROM tickets
            ORDER BY id DESC
        """).fetchall()

    conn.close()

    return render_template(
        'admin_dashboard.html',
        tickets=tickets,
        date_filter=date_filter
    )
@app.route("/admin_login", methods=["GET", "POST"])
def admin_login():
    message = ""

    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        if email == "admin@helpdesk.com" and password == "admin123":
            session.clear()
            session["role"] = "admin"

            return redirect(url_for("admin_dashboard"))

        else:
            message = "Invalid admin email or password."

    return render_template("admin_login.html", message=message) 
@app.route("/update_status/<int:ticket_id>", methods=["POST"])
def update_status(ticket_id):

    if session.get("role") != "admin":
        return redirect(url_for("admin_login"))

    status = request.form["status"]

    if status not in ["Open", "In Progress", "Closed"]:
        return "Invalid status", 400

    conn = sqlite3.connect("helpdesk.db")

    conn.execute(
        "UPDATE tickets SET status = ? WHERE id = ?",
        (status, ticket_id)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("admin_dashboard"))  
@app.route("/reply_ticket/<int:ticket_id>", methods=["POST"])
def reply_ticket(ticket_id):

    if session.get("role") != "admin":
        return redirect(url_for("admin_login"))

    admin_reply = request.form["admin_reply"]

    conn = sqlite3.connect("helpdesk.db")
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE tickets
        SET admin_reply = ?, reply_read = 0
        WHERE id = ?
    """, (admin_reply, ticket_id))

    conn.commit()
    conn.close()

    return redirect(url_for("admin_dashboard"))    
@app.route('/delete_ticket/<int:ticket_id>', methods=['POST'])
def delete_ticket(ticket_id):

    if session.get('role') != 'admin':
        return redirect(url_for('admin_login'))

    conn = sqlite3.connect('helpdesk.db')
    conn.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
    conn.commit()
    conn.close()

    return redirect(url_for('admin_dashboard'))
@app.route('/export_tickets')
def export_tickets():
    if session.get('role') != 'admin':
        return redirect(url_for('admin_login'))

    conn = sqlite3.connect('helpdesk.db')
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM tickets")
    tickets = cursor.fetchall()

    headers = [column[0] for column in cursor.description]
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(headers)
    writer.writerows(tickets)

    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={
            'Content-Disposition':
            'attachment; filename=helpdesk_tickets.csv'
        }
    )
if __name__ == "__main__":
    app.run(debug=True)
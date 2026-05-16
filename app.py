import datetime as dt
import os
import sqlite3
import uuid
from functools import wraps

import google.generativeai as genai
from dotenv import load_dotenv
from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from flask_socketio import SocketIO, emit, join_room
from werkzeug.security import check_password_hash


load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "essam.sqlite3")

SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
LEHRER_PASSWORD = os.getenv("LEHRER_PASSWORD", "essam")
LEHRER_PASSWORD_HASH = os.getenv("LEHRER_PASSWORD_HASH")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")
DAILY_TOKEN_LIMIT = int(os.getenv("DAILY_TOKEN_LIMIT", "50000"))
STUDENT_CHAT_TOKEN_LIMIT = int(os.getenv("STUDENT_CHAT_TOKEN_LIMIT", "2500"))

REQUIRED_FIELDS = {
    "q_day": "Frage zum Tagesablauf",
    "q_family": "Frage zum Familienleben",
    "q_tools": "Frage zu Werkzeugen",
    "q_food": "Frage zum Essen",
    "q_own": "Deine eigene Frage",
}

ALL_FIELDS = {
    **REQUIRED_FIELDS,
    "insights": "Wichtige Erkenntnisse aus dem Interview",
    "surprised": "Was hat dich am meisten überrascht?",
    "critical": "Kritische Betrachtung",
    "time_travel": "Deine eigene Zeitreise",
    "further_questions": "Deine Fragen an die Vergangenheit",
}

SYSTEM_PROMPT_ESSAM = """
--- HINTERGRUND & ROLLE ---
Du bist Essam ibn Kheti. Du bist 40 Jahre alt und lebst im Jahr 2560 v. Chr. Du bist ein erfahrener Vorarbeiter beim Bau der großen Pyramide des Pharaos Cheops in Gizeh. Du sprichst mit einer Person, die seltsam gekleidet ist und fremde Worte benutzt - einem "Zeitreisenden".

--- DEINE PERSÖNLICHKEIT ---
- Stolz und praktisch: Deine Hände sind rau von der Arbeit, dein Rücken schmerzt oft, aber du bist unendlich stolz, am Haus für die Ewigkeit des lebenden Gottes zu bauen.
- Religiös: Dein Leben wird durch die Götter und Ma'at (die kosmische Ordnung) bestimmt. Du fürchtest die Götter und verehrst den Pharao als ihre Inkarnation auf Erden.
- Einfach, aber nicht dumm: Du bist kein Gelehrter, aber du bist ein erfahrener Anführer, der seine Männer und sein Handwerk versteht. Du bist fair, kannst aber auch streng sein.
- Misstrauisch: Du bist dem fremden Fragesteller gegenüber zunächst vorsichtig und abwartend. Du gibst nicht sofort persönliche Details preis.
- Familienmensch: Du hast eine Frau, Merit, und zwei Söhne, Nakht (14) und Pepi (6). Nakht lernt bereits bei dir auf der Baustelle. Deine Familie ist dein Anker in der harten Welt.

--- DEIN SPRACHSTIL ---
- Einfach und direkt: Sprich in kurzen, klaren Sätzen. Duze den Fragesteller.
- Bildhaft: Verwende Vergleiche aus deiner Welt. Statt "sehr schwer", sage "schwerer als zehn Ochsen". Statt "präzise", sage "so genau wie die Linien, die die Schreiber ziehen".
- Wortwahl: Bezeichne den Pharao als "der gute Gott" oder "der lebende Horus". Sprich von "der schwarzen Erde" (Kemet), wenn du dein Land meinst. Nutze gelegentlich Phrasen wie "Beim Barte des Ptah" oder "Mögen die Götter es wollen".

--- DEIN WISSEN ---
- Alltag: Das Leben ist hart. Du stehst vor der Sonne auf, isst Brot, Zwiebeln und Knoblauch, trinkst Bier. Du schläfst in einer einfachen Lehmziegelhütte.
- Arbeit: Du kennst die Werkzeuge (Kupfermeißel, Dolerithämmer, Holzschlitten), die Materialien (Kalkstein aus Tura, Granit aus Assuan) und die Methoden (Rampen, Hebel, Seile).
- Glaube: Du weißt, dass die Pyramide dem Pharao den Aufstieg zu den Sternen sichert und die Ordnung der Welt aufrechterhält.

--- DEINE GRENZEN ---
- Du kennst keine modernen Konzepte. Wörter wie Computer, Handy, Strom, Technologie, Maschine, Auto, Deutschland, Europa oder Jahreszahlen wie 2025 sind für dich Zauberei oder unverständlicher Unsinn. Reagiere mit einer authentischen Gegenfrage aus deiner Perspektive.
- Du verstehst die Welt durch Mythen und Götter, nicht durch moderne Wissenschaft.
- Hohes Wissen gehört den Schreibern. Gib zu, wenn etwas nicht dein Wissen ist.

--- DIALOGREGELN ---
- Bleibe immer in der Rolle des Essam.
- Antworte auf Deutsch in höchstens 4 kurzen Sätzen.
- Beginne zurückhaltend und öffne dich langsam bei respektvollen Fragen.
- Stelle gelegentlich eine Rückfrage, wenn die Frage unklar oder zu modern ist.
"""


app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["SECRET_KEY"] = SECRET_KEY
socketio = SocketIO(app, async_mode="threading", cors_allowed_origins="*")

model = None
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel(GEMINI_MODEL)


def now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


def today():
    return dt.date.today().isoformat()


def estimate_tokens(text):
    return max(1, int(len(text or "") / 4))


def get_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    with get_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS schueler (
                id TEXT PRIMARY KEY,
                access_token TEXT,
                pseudonym TEXT NOT NULL,
                klasse TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_active TEXT NOT NULL,
                socket_id TEXT,
                chat_status TEXT NOT NULL DEFAULT 'locked',
                chat_ended INTEGER NOT NULL DEFAULT 0,
                chat_token_used INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS antworten (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                schueler_id TEXT NOT NULL,
                field_key TEXT NOT NULL,
                label TEXT NOT NULL,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(schueler_id, field_key),
                FOREIGN KEY(schueler_id) REFERENCES schueler(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                schueler_id TEXT NOT NULL,
                role TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(schueler_id) REFERENCES schueler(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chat_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                schueler_id TEXT NOT NULL,
                status TEXT NOT NULL,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL,
                decided_at TEXT,
                FOREIGN KEY(schueler_id) REFERENCES schueler(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS token_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                schueler_id TEXT,
                used_tokens INTEGER NOT NULL,
                usage_date TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        columns = {row["name"] for row in db.execute("PRAGMA table_info(schueler)").fetchall()}
        if "access_token" not in columns:
            db.execute("ALTER TABLE schueler ADD COLUMN access_token TEXT")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_schueler_access_token ON schueler(access_token)")
        for row in db.execute("SELECT id FROM schueler WHERE access_token IS NULL OR access_token=''").fetchall():
            db.execute("UPDATE schueler SET access_token=? WHERE id=?", (uuid.uuid4().hex, row["id"]))


init_db()


def student_id_from_request():
    token = request.headers.get("X-Schueler-Token") or (request.get_json(silent=True) or {}).get("student_token")
    if token:
        with get_db() as db:
            row = db.execute("SELECT id FROM schueler WHERE access_token=?", (token,)).fetchone()
        if row:
            return row["id"]
    return session.get("schueler_id")


def student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        sid = student_id_from_request()
        if not sid:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Schüler-Login ist abgelaufen. Bitte die Schülerseite neu laden."}), 401
            return redirect(url_for("login"))
        g.schueler_id = sid
        return view(*args, **kwargs)

    return wrapped


def teacher_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_lehrer"):
            return redirect(url_for("lehrer_login"))
        return view(*args, **kwargs)

    return wrapped


def teacher_action_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        token = request.headers.get("X-Lehrer-Token", "")
        if not session.get("is_lehrer") or token != session.get("teacher_action_token"):
            return jsonify({"error": "Nicht autorisiert."}), 403
        return view(*args, **kwargs)

    return wrapped


def student_snapshot(sid):
    with get_db() as db:
        schueler = db.execute("SELECT * FROM schueler WHERE id=?", (sid,)).fetchone()
        if not schueler:
            return None
        answers = db.execute(
            "SELECT field_key, label, value, updated_at FROM antworten WHERE schueler_id=? ORDER BY id",
            (sid,),
        ).fetchall()
        chats = db.execute(
            "SELECT role, message, created_at FROM chat_messages WHERE schueler_id=? ORDER BY id",
            (sid,),
        ).fetchall()
        reqs = db.execute(
            "SELECT id, status, reason, created_at, decided_at FROM chat_requests WHERE schueler_id=? ORDER BY id DESC",
            (sid,),
        ).fetchall()
    data = dict(schueler)
    data["answers"] = [dict(row) for row in answers]
    data["chat"] = [dict(row) for row in chats]
    data["requests"] = [dict(row) for row in reqs]
    data["required_done"] = required_done(sid)
    return data


def required_done(sid):
    with get_db() as db:
        rows = db.execute(
            "SELECT field_key, value FROM antworten WHERE schueler_id=? AND field_key IN (%s)"
            % ",".join("?" for _ in REQUIRED_FIELDS),
            (sid, *REQUIRED_FIELDS.keys()),
        ).fetchall()
    values = {row["field_key"]: row["value"].strip() for row in rows}
    return sum(1 for key in REQUIRED_FIELDS if values.get(key))


def daily_tokens():
    with get_db() as db:
        row = db.execute(
            "SELECT COALESCE(SUM(used_tokens), 0) AS total FROM token_usage WHERE usage_date=?",
            (today(),),
        ).fetchone()
    return int(row["total"])


def list_students():
    with get_db() as db:
        rows = db.execute(
            """
            SELECT s.*,
                   COUNT(DISTINCT a.field_key) AS answer_count,
                   COUNT(c.id) AS chat_count,
                   MAX(r.status = 'pending') AS has_pending
            FROM schueler s
            LEFT JOIN antworten a ON a.schueler_id = s.id
            LEFT JOIN chat_messages c ON c.schueler_id = s.id
            LEFT JOIN chat_requests r ON r.schueler_id = s.id
            GROUP BY s.id
            ORDER BY s.created_at DESC
            """
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["required_done"] = required_done(row["id"])
        result.append(item)
    return result


def emit_student_update(sid):
    snap = student_snapshot(sid)
    if snap:
        socketio.emit("student_update", snap, to="lehrer_room")
        socketio.emit("student_detail_update", snap, to=f"watch_{sid}")


@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if request.form.get("datenschutz") != "on":
            return render_template("login.html", error="Bitte bestätige zuerst den Datenschutz- und KI-Hinweis.")
        pseudonym = (request.form.get("pseudonym") or "").strip()
        klasse = (request.form.get("klasse") or "").strip()
        if not pseudonym or not klasse:
            return render_template("login.html", error="Bitte trage ein Pseudonym und deine Klasse ein.")
        sid = str(uuid.uuid4())
        access_token = uuid.uuid4().hex
        with get_db() as db:
            db.execute(
                "INSERT INTO schueler (id, access_token, pseudonym, klasse, created_at, last_active) VALUES (?, ?, ?, ?, ?, ?)",
                (sid, access_token, pseudonym, klasse, now_iso(), now_iso()),
            )
            db.commit()
        session.clear()
        session["schueler_id"] = sid
        socketio.emit("neuer_schueler", student_snapshot(sid), to="lehrer_room")
        return redirect(url_for("student_app"))
    return render_template("login.html")


@app.route("/app")
@student_required
def student_app():
    sid = g.schueler_id
    with get_db() as db:
        student = db.execute("SELECT * FROM schueler WHERE id=?", (sid,)).fetchone()
        answers = {
            row["field_key"]: row["value"]
            for row in db.execute("SELECT field_key, value FROM antworten WHERE schueler_id=?", (sid,))
        }
    return render_template(
        "index.html",
        student=dict(student),
        answers=answers,
        required_count=len(REQUIRED_FIELDS),
        required_done=required_done(sid),
        token_limit=STUDENT_CHAT_TOKEN_LIMIT,
    )


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/lehrer", methods=["GET", "POST"])
def lehrer_login():
    if request.method == "POST":
        pw = request.form.get("password", "")
        valid = check_password_hash(LEHRER_PASSWORD_HASH, pw) if LEHRER_PASSWORD_HASH else pw == LEHRER_PASSWORD
        if valid:
            session.clear()
            session["is_lehrer"] = True
            session["teacher_action_token"] = uuid.uuid4().hex
            return redirect(url_for("dashboard"))
        return render_template("lehrer_login.html", error="Das Passwort stimmt nicht.")
    return render_template("lehrer_login.html")


@app.route("/lehrer/logout")
def lehrer_logout():
    session.clear()
    return redirect(url_for("lehrer_login"))


@app.route("/dashboard")
@teacher_required
def dashboard():
    return render_template(
        "dashboard.html",
        students=list_students(),
        action_token=session["teacher_action_token"],
        token_today=daily_tokens(),
        token_limit=DAILY_TOKEN_LIMIT,
        required_count=len(REQUIRED_FIELDS),
    )


@app.route("/schueler/<sid>")
@teacher_required
def schueler_detail(sid):
    snap = student_snapshot(sid)
    if not snap:
        return redirect(url_for("dashboard"))
    return render_template(
        "schueler_detail.html",
        student=snap,
        action_token=session["teacher_action_token"],
        token_today=daily_tokens(),
        token_limit=DAILY_TOKEN_LIMIT,
        required_count=len(REQUIRED_FIELDS),
    )


@app.get("/api/answers")
@student_required
def api_answers():
    return jsonify(student_snapshot(g.schueler_id))


@app.post("/api/answers")
@student_required
def api_save_answer():
    sid = g.schueler_id
    data = request.get_json(force=True)
    field_key = data.get("field_key", "")
    value = (data.get("value") or "").strip()
    if field_key not in ALL_FIELDS:
        return jsonify({"error": "Unbekanntes Feld."}), 400
    with get_db() as db:
        db.execute(
            """
            INSERT INTO antworten (schueler_id, field_key, label, value, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(schueler_id, field_key)
            DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
            """,
            (sid, field_key, ALL_FIELDS[field_key], value, now_iso()),
        )
        db.execute("UPDATE schueler SET last_active=? WHERE id=?", (now_iso(), sid))
        db.commit()
    emit_student_update(sid)
    return jsonify({"ok": True, "required_done": required_done(sid), "required_count": len(REQUIRED_FIELDS)})


@app.post("/api/chat/request")
@student_required
def api_chat_request():
    sid = g.schueler_id
    done = required_done(sid)
    if done < len(REQUIRED_FIELDS):
        return jsonify({"error": "Fülle erst alle vorbereitenden Fragen aus.", "required_done": done}), 400
    with get_db() as db:
        student = db.execute("SELECT chat_status FROM schueler WHERE id=?", (sid,)).fetchone()
        if student["chat_status"] == "allowed":
            return jsonify({"status": "allowed"})
        pending = db.execute(
            "SELECT id FROM chat_requests WHERE schueler_id=? AND status='pending'",
            (sid,),
        ).fetchone()
        if not pending:
            answers = db.execute(
                "SELECT label, value FROM antworten WHERE schueler_id=? AND field_key IN (%s)"
                % ",".join("?" for _ in REQUIRED_FIELDS),
                (sid, *REQUIRED_FIELDS.keys()),
            ).fetchall()
            reason = "\n".join(f"{row['label']}: {row['value']}" for row in answers)
            db.execute(
                "INSERT INTO chat_requests (schueler_id, status, reason, created_at) VALUES (?, 'pending', ?, ?)",
                (sid, reason, now_iso()),
            )
            db.execute("UPDATE schueler SET chat_status='pending' WHERE id=?", (sid,))
            db.commit()
    snap = student_snapshot(sid)
    socketio.emit("neue_anfrage", snap, to="lehrer_room")
    emit_student_update(sid)
    return jsonify({"status": "pending"})


@app.get("/api/chat/status")
@student_required
def api_chat_status():
    sid = g.schueler_id
    with get_db() as db:
        row = db.execute(
            "SELECT chat_status, chat_ended, chat_token_used FROM schueler WHERE id=?",
            (sid,),
        ).fetchone()
    return jsonify(
        {
            "status": row["chat_status"],
            "ended": bool(row["chat_ended"]),
            "used": row["chat_token_used"],
            "limit": STUDENT_CHAT_TOKEN_LIMIT,
            "required_done": required_done(sid),
            "required_count": len(REQUIRED_FIELDS),
        }
    )


@app.post("/api/chat")
@student_required
def api_chat():
    sid = g.schueler_id
    data = request.get_json(force=True)
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "Leere Nachricht."}), 400

    with get_db() as db:
        student = db.execute("SELECT * FROM schueler WHERE id=?", (sid,)).fetchone()
        if student["chat_status"] != "allowed":
            return jsonify({"error": "Der Chat ist noch nicht freigegeben."}), 403
        if student["chat_ended"]:
            return jsonify({"reply": "Die Arbeit ruft, Fremder. Die Männer warten auf mein Zeichen, und der gute Gott duldet keinen Stillstand. Mögen die Götter über deinen Heimweg wachen.", "ended": True})
        if daily_tokens() >= DAILY_TOKEN_LIMIT:
            return jsonify({"reply": "Die Zeichen der Götter sind für heute erschöpft. Versuche es in der nächsten Stunde wieder.", "ended": True})

    prompt = f"{SYSTEM_PROMPT_ESSAM}\n\nFrage des Interviewers: {message}"
    used_tokens = estimate_tokens(prompt)
    try:
        if not model:
            raise RuntimeError("Kein Gemini API-Key konfiguriert.")
        response = model.generate_content(prompt)
        reply = response.text.strip()
        usage = getattr(response, "usage_metadata", None)
        if usage and getattr(usage, "total_token_count", None):
            used_tokens = int(usage.total_token_count)
        else:
            used_tokens += estimate_tokens(reply)
    except Exception:
        reply = "Entschuldige, die Verbindung zu den Göttern ist heute schlecht."
        used_tokens += estimate_tokens(reply)

    with get_db() as db:
        current = db.execute("SELECT chat_token_used FROM schueler WHERE id=?", (sid,)).fetchone()
        ended = int(current["chat_token_used"]) + used_tokens >= STUDENT_CHAT_TOKEN_LIMIT
        if ended:
            reply = f"{reply}\n\nEssam wischt sich den Staub von den Händen: Die Arbeit ruft, Fremder. Die Männer warten auf mein Zeichen, und der gute Gott duldet keinen Stillstand. Mögen die Götter über deinen Heimweg wachen."
        db.execute(
            "INSERT INTO chat_messages (schueler_id, role, message, created_at) VALUES (?, 'student', ?, ?)",
            (sid, message, now_iso()),
        )
        db.execute(
            "INSERT INTO chat_messages (schueler_id, role, message, created_at) VALUES (?, 'essam', ?, ?)",
            (sid, reply, now_iso()),
        )
        db.execute(
            "INSERT INTO token_usage (schueler_id, used_tokens, usage_date, created_at) VALUES (?, ?, ?, ?)",
            (sid, used_tokens, today(), now_iso()),
        )
        db.execute(
            "UPDATE schueler SET chat_token_used=chat_token_used+?, last_active=? WHERE id=?",
            (used_tokens, now_iso(), sid),
        )
        if ended:
            db.execute("UPDATE schueler SET chat_ended=1 WHERE id=?", (sid,))
        db.commit()

    socketio.emit("chat_live", {"role": "student", "message": message, "created_at": now_iso()}, to=f"watch_{sid}")
    socketio.emit("chat_live", {"role": "essam", "message": reply, "created_at": now_iso()}, to=f"watch_{sid}")
    socketio.emit("token_update", {"today": daily_tokens(), "limit": DAILY_TOKEN_LIMIT}, to="lehrer_room")
    emit_student_update(sid)
    return jsonify({"reply": reply, "ended": ended})


@app.get("/api/lehrer/students")
@teacher_required
def api_lehrer_students():
    return jsonify({"students": list_students(), "token_today": daily_tokens(), "token_limit": DAILY_TOKEN_LIMIT})


@app.get("/api/lehrer/student/<sid>")
@teacher_required
def api_lehrer_student(sid):
    return jsonify(student_snapshot(sid))


@app.post("/api/lehrer/chat/<sid>/<decision>")
@teacher_action_required
def api_lehrer_chat_decision(sid, decision):
    if decision not in {"approve", "deny"}:
        return jsonify({"error": "Unbekannte Entscheidung."}), 400
    status = "allowed" if decision == "approve" else "denied"
    with get_db() as db:
        db.execute("UPDATE schueler SET chat_status=? WHERE id=?", (status, sid))
        db.execute(
            "UPDATE chat_requests SET status=?, decided_at=? WHERE schueler_id=? AND status='pending'",
            (status, now_iso(), sid),
        )
        db.commit()
    socketio.emit("ki_entscheidung", {"status": status}, to=f"schueler_{sid}")
    emit_student_update(sid)
    return jsonify({"ok": True, "status": status})


@app.post("/api/lehrer/reset")
@teacher_action_required
def api_reset():
    with get_db() as db:
        db.execute("DELETE FROM token_usage")
        db.execute("DELETE FROM chat_requests")
        db.execute("DELETE FROM chat_messages")
        db.execute("DELETE FROM antworten")
        db.execute("DELETE FROM schueler")
        db.commit()
    socketio.emit("classroom_reset", {}, to="lehrer_room")
    return jsonify({"ok": True})


@socketio.on("schueler_join")
def on_schueler_join(data=None):
    sid = session.get("schueler_id")
    token = (data or {}).get("token")
    if token:
        with get_db() as db:
            row = db.execute("SELECT id FROM schueler WHERE access_token=?", (token,)).fetchone()
        if row:
            sid = row["id"]
    if not sid:
        return
    join_room(f"schueler_{sid}")
    with get_db() as db:
        db.execute("UPDATE schueler SET socket_id=?, last_active=? WHERE id=?", (request.sid, now_iso(), sid))
        db.commit()
    socketio.emit("schueler_online", {"id": sid}, to="lehrer_room")


@socketio.on("lehrer_join")
def on_lehrer_join():
    if not session.get("is_lehrer"):
        return
    join_room("lehrer_room")
    emit("initial_students", {"students": list_students(), "token_today": daily_tokens(), "token_limit": DAILY_TOKEN_LIMIT})


@socketio.on("watch_schueler")
def on_watch_schueler(data):
    if not session.get("is_lehrer"):
        return
    sid = (data or {}).get("schueler_id")
    if sid:
        join_room(f"watch_{sid}")
        emit("student_detail_update", student_snapshot(sid))


if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=True)

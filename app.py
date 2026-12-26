from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    jsonify,
    send_from_directory,
    g
)

from flask_socketio import (
    SocketIO,
    emit,
    join_room,
    leave_room
)

from werkzeug.utils import secure_filename

import pyodbc
import random
import string
import os
import uuid
import hmac
from werkzeug.security import generate_password_hash, check_password_hash


# =========================================================
# FLASK APPLICATION
# =========================================================

app = Flask(__name__)

app.secret_key = os.environ.get("SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Set SECRET_KEY before starting the application.")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
    MAX_CONTENT_LENGTH=16 * 1024 * 1024,
)


# =========================================================
# FILE UPLOAD CONFIGURATION
# =========================================================

UPLOAD_FOLDER = os.path.join(
    app.root_path,
    "uploads"
)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(
    UPLOAD_FOLDER,
    exist_ok=True
)


ALLOWED_EXTENSIONS = {
    "pdf",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "ppt",
    "pptx",
    "txt",
    "csv",
    "jpg",
    "jpeg",
    "png",
    "gif",
    "zip"
}


def allowed_file(filename):

    return (
        "." in filename
        and
        filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


# =========================================================
# SOCKET.IO
# =========================================================

socketio = SocketIO(
    app,
    cors_allowed_origins=None
)


# =========================================================
# DATABASE CONNECTION
# =========================================================

class Database:
    """One SQL connection per Flask application context."""
    def _connection(self):
        if "db_connection" not in g:
            server = os.environ.get("DB_SERVER")
            database = os.environ.get("DB_NAME")
            if not server or not database:
                raise RuntimeError("Set DB_SERVER and DB_NAME before starting.")
            driver = os.environ.get("DB_DRIVER", "SQL Server")
            g.db_connection = pyodbc.connect(
                f"Driver={{{driver}}};Server={server};"
                f"Database={database};Trusted_Connection=yes;"
            )
            g.db_connection.autocommit = False
        return g.db_connection

    def cursor(self):
        return self._connection().cursor()

    def commit(self):
        self._connection().commit()

    def rollback(self):
        self._connection().rollback()

conn = Database()

@app.teardown_appcontext
def close_database(error):
    connection = g.pop("db_connection", None)
    if connection is not None:
        if error:
            connection.rollback()
        connection.close()

# =========================================================
# HELPER FUNCTIONS
# =========================================================

def generate_code():

    return ''.join(
        random.choices(
            string.ascii_uppercase + string.digits,
            k=6
        )
    )


def is_logged_in():

    return "username" in session


def is_admin():

    # Users table currently does NOT contain Role column.
    # So normal users are treated as Student.
    return False


def get_meeting_code():

    return session.get(
        "meeting_code",
        "GENERAL"
    )


# =========================================================
# HOME
# =========================================================

@app.route("/")
def home():

    return render_template(
        "index.html"
    )


# =========================================================
# REGISTER
# =========================================================

@app.route(
    "/register",
    methods=["GET", "POST"]
)
def register():

    if request.method == "POST":

        fullname = request.form.get(
            "fullname",
            ""
        ).strip()

        username = request.form.get(
            "username",
            ""
        ).strip()

        email = request.form.get(
            "email",
            ""
        ).strip()

        mobile = request.form.get(
            "mobile",
            ""
        ).strip()

        password = request.form.get(
            "password",
            ""
        )

        confirm = request.form.get(
            "confirm",
            ""
        )


        if not fullname:
            return "Full Name is required", 400

        if not username:
            return "Username is required", 400

        if not password:
            return "Password is required", 400

        if password != confirm:

            return (
                "Password and Confirm Password do not match",
                400
            )


        cursor = conn.cursor()

        try:

            # IMPORTANT:
            # Users table has only:
            # UserId
            # FullName
            # UserName
            # EmailId
            # MobileNumber
            # Password

            cursor.execute(
                """
                INSERT INTO dbo.Users
                (
                    FullName,
                    UserName,
                    EmailId,
                    MobileNumber,
                    Password
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    fullname,
                    username,
                    email,
                    mobile,
                    generate_password_hash(password)
                )
            )

            conn.commit()

        except Exception as e:

            conn.rollback()

            return (
                "Registration Error. Check server configuration.",
                500
            )


        return redirect(
            url_for("login")
        )


    return render_template(
        "register.html"
    )


# =========================================================
# LOGIN
# =========================================================

@app.route(
    "/login",
    methods=["GET", "POST"]
)
def login():

    error = None


    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        password = request.form.get(
            "password",
            ""
        )


        if not username or not password:

            error = "Username and Password are required"

            return render_template(
                "login.html",
                error=error
            )


        cursor = conn.cursor()


        try:

            # IMPORTANT:
            # Role column removed because it does not exist.

            cursor.execute(
                """
                SELECT
                    UserId,
                    FullName,
                    UserName,
                    Password
                FROM dbo.Users
                WHERE UserName = ?
                """,
                (
                    username,
                )
            )

            user = cursor.fetchone()

        except Exception as e:

            return (
                "Login Database Error. Check server configuration.",
                500
            )


        stored = str(user.Password) if user else ""
        modern = stored.startswith(("scrypt:", "pbkdf2:"))
        valid = bool(user) and (
            check_password_hash(stored, password) if modern
            else hmac.compare_digest(stored, password)
        )
        if valid and not modern:
            cursor.execute("UPDATE dbo.Users SET Password = ? WHERE UserId = ?",
                           (generate_password_hash(password), user.UserId))
            conn.commit()

        if valid:
            session.clear()
            session["username"] = user.UserName
            session["meeting_code"] = "GENERAL"

            # Since Role column does not exist
            # default role is Student.
            session["role"] = "Student"


            return redirect(
                url_for("dashboard")
            )


        error = "Invalid Username or Password"


    return render_template(
        "login.html",
        error=error
    )


# =========================================================
# LOGOUT
# =========================================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(
        url_for("login")
    )


# =========================================================
# DASHBOARD
# =========================================================

@app.route("/dashboard")
def dashboard():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    return render_template(
        "dashboard.html",
        username=session["username"],
        role=session.get(
            "role",
            "Student"
        )
    )


# =========================================================
# MEETING MANAGEMENT
# =========================================================

@app.route("/meeting_management")
def meeting_management():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    return render_template(
        "meeting.html"
    )


# =========================================================
# CREATE MEETING
# =========================================================

@app.route(
    "/create_meeting",
    methods=["GET", "POST"]
)
def create_meeting():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    if request.method == "POST":

        title = request.form.get(
            "title",
            ""
        ).strip()

        date = request.form.get(
            "date",
            ""
        )

        time = request.form.get(
            "time",
            ""
        )

        code = generate_code()


        cursor = conn.cursor()

        try:

            cursor.execute(
                """
                INSERT INTO dbo.Meetings
                (
                    MeetingCode,
                    MeetingTitle,
                    CreatedBy,
                    MeetingDate,
                    MeetingTime
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    code,
                    title,
                    session["username"],
                    date,
                    time
                )
            )

            conn.commit()

        except Exception as e:

            conn.rollback()

            return (
                "Meeting Creation Error. Check server configuration.",
                500
            )


        session["meeting_code"] = code


        return render_template(
            "success.html",
            code=code
        )


    return render_template(
        "create.html"
    )


# =========================================================
# JOIN MEETING
# =========================================================

@app.route(
    "/join_meeting",
    methods=["GET", "POST"]
)
def join_meeting():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    if request.method == "POST":

        code = request.form.get(
            "code",
            ""
        ).strip().upper()


        cursor = conn.cursor()


        try:

            cursor.execute(
                """
                SELECT
                    MeetingId,
                    MeetingCode,
                    MeetingTitle,
                    CreatedBy,
                    MeetingDate,
                    MeetingTime
                FROM dbo.Meetings
                WHERE MeetingCode = ?
                """,
                (code,)
            )

            meeting = cursor.fetchone()

        except Exception as e:

            return (
                "Join Meeting Error. Check server configuration.",
                500
            )


        if meeting:

            session["meeting_code"] = code


            return render_template(
                "details.html",
                meeting=meeting
            )


        return (
            "Invalid Meeting Code",
            404
        )


    return render_template(
        "joinmeeting.html"
    )


# =========================================================
# MEETING PAGE
# =========================================================

@app.route(
    "/meeting",
    methods=["GET", "POST"]
)
def meeting():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    return render_template(
        "meeting.html"
    )


# =========================================================
# VIDEO PAGE
# =========================================================

@app.route(
    "/video",
    methods=["GET", "POST"]
)
def video():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    username = session.get(
        "username",
        "Guest"
    )

    meeting_code = get_meeting_code()


    print(
        "=================================================="
    )

    print(
        f"VIDEO ROUTE CALLED"
    )

    print(
        f"User        : {username}"
    )

    print(
        f"Meeting Code: {meeting_code}"
    )

    print(
        "=================================================="
    )


    return render_template(
        "video.html",
        username=username,
        meeting_code=meeting_code
    )


# =========================================================
# LIVE CHAT PAGE
# =========================================================

@app.route(
    "/chat",
    methods=["GET", "POST"]
)
def chat():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    username = session["username"]

    role = session.get(
        "role",
        "Student"
    )

    meeting_code = get_meeting_code()


    cursor = conn.cursor()

    messages = []


    try:

        cursor.execute(
            """
            SELECT
                MessageID,
                UserName,
                Message,
                SentAt
            FROM dbo.ChatMessages
            WHERE MeetingCode = ?
            ORDER BY MessageID ASC
            """,
            (
                meeting_code,
            )
        )


        messages = cursor.fetchall()

    except Exception as e:

        print(
            "CHAT LOAD ERROR:",
            e
        )


    return render_template(
        "chat.html",
        username=username,
        role=role,
        messages=messages,
        meeting_code=meeting_code
    )


# =========================================================
# SOCKET.IO - JOIN CHAT
# =========================================================

@socketio.on("join_chat")
def handle_join_chat(data):

    if not is_logged_in():

        return


    data = data or {}


    meeting_code = get_meeting_code()


    meeting_code = str(
        meeting_code
    ).strip().upper()


    username = session.get(
        "username",
        "Unknown"
    )


    role = session.get(
        "role",
        "Student"
    )


    room = "chat_" + meeting_code


    join_room(room)


    print(
        f"{username} ({role}) "
        f"joined chat room: {meeting_code}"
    )


    emit(
        "chat_user_joined",
        {
            "username": username,
            "role": role,
            "message":
                f"{username} joined the chat."
        },
        room=room,
        include_self=False
    )


# =========================================================
# SOCKET.IO - LEAVE CHAT
# =========================================================

@socketio.on("leave_chat")
def handle_leave_chat(data):

    if not is_logged_in():

        return


    data = data or {}


    meeting_code = get_meeting_code()


    meeting_code = str(
        meeting_code
    ).strip().upper()


    username = session.get(
        "username",
        "Unknown"
    )


    role = session.get(
        "role",
        "Student"
    )


    room = "chat_" + meeting_code


    leave_room(room)


    emit(
        "chat_user_left",
        {
            "username": username,
            "role": role,
            "message":
                f"{username} left the chat."

                
        },
        room=room,
        include_self=False


    )


# =========================================================
# SOCKET.IO - SEND CHAT MESSAGE
# =========================================================

@socketio.on("send_chat_message")
def handle_send_chat_message(data):

    if not is_logged_in():

        return


    data = data or {}


    message = str(
        data.get(
            "message",
            ""
        )
    ).strip()


    meeting_code = get_meeting_code()


    meeting_code = str(
        meeting_code
    ).strip().upper()


    if not message:

        return


    username = session.get(
        "username",
        "Unknown"
    )


    role = session.get(
        "role",
        "Student"
    )


    room = "chat_" + meeting_code


    print(
        f"CHAT: {username} ({role}) -> {message}"
    )


    try:

        cursor = conn.cursor()


        cursor.execute(
            """
            INSERT INTO dbo.ChatMessages
            (
                MeetingCode,
                UserName,
                Message
            )
            VALUES (?, ?, ?)
            """,
            (
                meeting_code,
                username,
                message
            )
        )


        conn.commit()


        cursor.execute(
            """
            SELECT TOP 1
                MessageID,
                UserName,
                Message,
                SentAt
            FROM dbo.ChatMessages
            WHERE MeetingCode = ?
            AND UserName = ?
            AND Message = ?
            ORDER BY MessageID DESC
            """,
            (
                meeting_code,
                username,
                message
            )
        )


        saved_message = cursor.fetchone()


        if saved_message:

            message_id = saved_message.MessageID

            sent_at = str(
                saved_message.SentAt
            )

        else:

            message_id = 0

            sent_at = ""


    except Exception as e:

        conn.rollback()


        print(
            "CHAT INSERT ERROR:",
            e
        )


        emit(
            "chat_error",
            {
                "message":
                    "Unable to save message."
            }
        )

        return


    emit(
        "receive_chat_message",
        {
            "message_id": message_id,
            "username": username,
            "role": role,
            "message": message,
            "sent_at": sent_at
        },
        room=room
    )


# =========================================================
# VOICE PAGE
# =========================================================

@app.route(
    "/voice",
    methods=["GET", "POST"]
)
def voice():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    return render_template(
        "voice.html",
        username=session["username"],
        meeting_code=get_meeting_code()
    )


# =========================================================
# GET VOICE NOTES
# =========================================================

@app.route(
    "/voice_notes",
    methods=["GET"]
)
def voice_notes():

    if not is_logged_in():

        return jsonify({
            "success": False,
            "message": "Please login first.",
            "notes": []
        })


    meeting_code = get_meeting_code()

    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            SELECT
                NoteID,
                MeetingCode,
                UserName,
                VoiceText,
                CreatedAt
            FROM dbo.VoiceNotes
            WHERE MeetingCode = ?
            ORDER BY NoteID DESC
            """,
            (
                meeting_code,
            )
        )

        rows = cursor.fetchall()

    except Exception as e:

        return jsonify({
            "success": False,
            "message": "Server error. Check server configuration.",
            "notes": []
        })


    notes = []


    for row in rows:

        notes.append({
            "id": row.NoteID,
            "meeting_code": row.MeetingCode,
            "username": row.UserName,
            "voice_text": row.VoiceText,
            "created_at": str(row.CreatedAt)
        })


    return jsonify({
        "success": True,
        "notes": notes
    })


# =========================================================
# SAVE VOICE NOTE
# =========================================================

@app.route(
    "/save_voice_note",
    methods=["POST"]
)
def save_voice_note():

    if not is_logged_in():

        return jsonify({
            "success": False,
            "message": "Please login first."
        })


    voice_text = request.form.get(
        "voice_text",
        ""
    ).strip()


    if not voice_text:

        return jsonify({
            "success": False,
            "message": "Voice text is empty."
        })


    meeting_code = get_meeting_code()

    username = session["username"]

    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            INSERT INTO dbo.VoiceNotes
            (
                MeetingCode,
                UserName,
                VoiceText
            )
            VALUES (?, ?, ?)
            """,
            (
                meeting_code,
                username,
                voice_text
            )
        )

        conn.commit()

    except Exception as e:

        conn.rollback()

        return jsonify({
            "success": False,
            "message": "Server error. Check server configuration."
        })


    return jsonify({
        "success": True,
        "message":
            "Voice note saved successfully."
    })


# =========================================================
# WHITEBOARD
# =========================================================

@app.route(
    "/whiteboard",
    methods=["GET", "POST"]
)
def whiteboard():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    return render_template(
        "whiteboard.html",
        is_admin=is_admin(),
        username=session["username"],
        role=session.get(
            "role",
            "Student"
        ),
        meeting_code=get_meeting_code()
    )


# =========================================================
# JOIN WHITEBOARD
# =========================================================

@socketio.on("join_whiteboard")
def handle_join_whiteboard(data):

    if not is_logged_in():

        return


    data = data or {}


    meeting_code = get_meeting_code()


    meeting_code = str(
        meeting_code
    ).strip().upper()


    username = session.get(
        "username",
        "Unknown"
    )


    join_room(meeting_code)


    emit(
        "user_joined",
        {
            "username": username,
            "message":
                f"{username} joined the whiteboard."
        },
        room=meeting_code,
        include_self=False
    )


# =========================================================
# LEAVE WHITEBOARD
# =========================================================

@socketio.on("leave_whiteboard")
def handle_leave_whiteboard(data):

    data = data or {}


    meeting_code = get_meeting_code()


    meeting_code = str(
        meeting_code
    ).strip().upper()


    username = session.get(
        "username",
        "Unknown"
    )


    leave_room(meeting_code)


    emit(
        "user_left",
        {
            "username": username,
            "message":
                f"{username} left the whiteboard."
        },
        room=meeting_code
    )


# =========================================================
# WHITEBOARD DRAW
# =========================================================

@socketio.on("whiteboard_draw")
def handle_whiteboard_draw(data):

    if not is_logged_in():

        return


    data = data or {}


    meeting_code = get_meeting_code()


    meeting_code = str(
        meeting_code
    ).strip().upper()


    emit(
        "whiteboard_draw",
        data,
        room=meeting_code,
        include_self=False
    )


# =========================================================
# WHITEBOARD CLEAR
# =========================================================

@socketio.on("whiteboard_clear")
def handle_whiteboard_clear(data):

    if not is_logged_in():

        return


    data = data or {}


    meeting_code = get_meeting_code()


    meeting_code = str(
        meeting_code
    ).strip().upper()


    emit(
        "whiteboard_clear",
        {},
        room=meeting_code,
        include_self=False
    )


# =========================================================
# WHITEBOARD CURSOR
# =========================================================

@socketio.on("whiteboard_cursor")
def handle_whiteboard_cursor(data):

    if not is_logged_in():

        return


    data = data or {}


    meeting_code = get_meeting_code()


    meeting_code = str(
        meeting_code
    ).strip().upper()


    data["username"] = session.get(
        "username",
        "Unknown"
    )


    emit(
        "whiteboard_cursor",
        data,
        room=meeting_code,
        include_self=False
    )


# =========================================================
# SAVE WHITEBOARD VERSION
# =========================================================

@app.route(
    "/save_whiteboard_version",
    methods=["POST"]
)
def save_whiteboard_version():

    if not is_logged_in():

        return jsonify({
            "success": False,
            "message": "Please login first."
        })


    canvas_data = request.form.get(
        "canvas_data",
        ""
    )


    version_name = request.form.get(
        "version_name",
        ""
    ).strip()


    if not canvas_data:

        return jsonify({
            "success": False,
            "message": "Canvas data is missing."
        })


    if not version_name:

        version_name = "Untitled Version"


    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            INSERT INTO dbo.WhiteboardVersions
            (
                MeetingCode,
                UserName,
                VersionName,
                CanvasData
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                get_meeting_code(),
                session["username"],
                version_name,
                canvas_data
            )
        )

        conn.commit()

    except Exception as e:

        conn.rollback()

        return jsonify({
            "success": False,
            "message": "Server error. Check server configuration."
        })


    return jsonify({
        "success": True,
        "message":
            "Version saved successfully."
    })


# =========================================================
# WHITEBOARD VERSIONS
# =========================================================

@app.route(
    "/whiteboard_versions",
    methods=["GET"]
)
def whiteboard_versions():

    if not is_logged_in():

        return jsonify({
            "success": False,
            "versions": []
        })


    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            SELECT
                VersionID,
                UserName,
                VersionName,
                CreatedAt
            FROM dbo.WhiteboardVersions
            WHERE MeetingCode = ?
            ORDER BY VersionID DESC
            """,
            (
                get_meeting_code(),
            )
        )

        rows = cursor.fetchall()

    except Exception as e:

        return jsonify({
            "success": False,
            "message": "Server error. Check server configuration.",
            "versions": []
        })


    versions = []


    for row in rows:

        versions.append({
            "id": row.VersionID,
            "username": row.UserName,
            "name": row.VersionName,
            "created_at": str(row.CreatedAt)
        })


    return jsonify({
        "success": True,
        "versions": versions
    })


# =========================================================
# SINGLE WHITEBOARD VERSION
# =========================================================

@app.route(
    "/whiteboard_version/<int:version_id>",
    methods=["GET"]
)
def whiteboard_version(version_id):

    if not is_logged_in():

        return jsonify({
            "success": False,
            "message": "Please login first."
        })


    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            SELECT
                VersionID,
                UserName,
                VersionName,
                CanvasData,
                CreatedAt
            FROM dbo.WhiteboardVersions
            WHERE VersionID = ? AND MeetingCode = ?
            """,
            (
                version_id, get_meeting_code(),
            )
        )

        row = cursor.fetchone()

    except Exception as e:

        return jsonify({
            "success": False,
            "message": "Server error. Check server configuration."
        })


    if not row:

        return jsonify({
            "success": False,
            "message": "Version not found."
        })


    return jsonify({
        "success": True,
        "version": {
            "id": row.VersionID,
            "username": row.UserName,
            "name": row.VersionName,
            "canvas_data": row.CanvasData,
            "created_at": str(row.CreatedAt)
        }
    })


# =========================================================
# DELETE WHITEBOARD VERSION
# =========================================================

@app.route(
    "/delete_whiteboard_version/<int:version_id>",
    methods=["POST"]
)
def delete_whiteboard_version(version_id):

    if not is_logged_in():

        return jsonify({
            "success": False,
            "message": "Please login first."
        })


    if not is_admin():

        return jsonify({
            "success": False,
            "message":
                "Admin permission required."
        }), 403


    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            DELETE FROM dbo.WhiteboardVersions
            WHERE VersionID = ? AND MeetingCode = ?
            """,
            (
                version_id, get_meeting_code(),
            )
        )

        conn.commit()

    except Exception as e:

        conn.rollback()

        return jsonify({
            "success": False,
            "message": "Server error. Check server configuration."
        })


    return jsonify({
        "success": True,
        "message":
            "Version deleted successfully."
    })


# =========================================================
# FILE SHARING DEFAULT
# =========================================================

@app.route(
    "/files",
    methods=["GET", "POST"]
)
def files():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    return redirect(
        url_for(
            "file_sharing",
            meeting_code=get_meeting_code()
        )
    )


# =========================================================
# FILE SHARING
# =========================================================

@app.route(
    "/files/<meeting_code>",
    methods=["GET", "POST"]
)
def file_sharing(meeting_code):

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    meeting_code = meeting_code.strip().upper()

    if meeting_code != get_meeting_code():
        return "Access denied", 403


    cursor = conn.cursor()


    if request.method == "POST":

        if "file" not in request.files:

            return "No file selected", 400


        file = request.files["file"]


        if file.filename == "":

            return "No file selected", 400


        if not allowed_file(file.filename):

            return "File type not allowed", 400


        original_name = secure_filename(
            file.filename
        )


        if not original_name:

            return "Invalid file name", 400


        extension = os.path.splitext(
            original_name
        )[1].lower()


        stored_name = (
            f"{uuid.uuid4().hex}"
            f"{extension}"
        )


        file_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            stored_name
        )


        file.save(file_path)


        try:

            cursor.execute(
                """
                INSERT INTO dbo.SharedFiles
                (
                    MeetingCode,
                    OriginalFileName,
                    StoredFileName,
                    UploadedBy
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    meeting_code,
                    original_name,
                    stored_name,
                    session["username"]
                )
            )

            conn.commit()

        except Exception as e:

            conn.rollback()


            if os.path.exists(file_path):

                os.remove(file_path)


            return (
                "File Upload Error. Check server configuration.",
                500
            )


        return redirect(
            url_for(
                "file_sharing",
                meeting_code=meeting_code
            )
        )


    try:

        cursor.execute(
            """
            SELECT
                FileId,
                OriginalFileName,
                UploadedBy,
                UploadedAt
            FROM dbo.SharedFiles
            WHERE MeetingCode = ?
            ORDER BY UploadedAt DESC
            """,
            (
                meeting_code,
            )
        )

        shared_files = cursor.fetchall()

    except Exception as e:

        return (
            "File Load Error. Check server configuration.",
            500
        )


    return render_template(
        "files.html",
        meeting_code=meeting_code,
        files=shared_files
    )


# =========================================================
# DOWNLOAD FILE
# =========================================================

@app.route(
    "/download/<int:file_id>",
    methods=["GET"]
)
def download_file(file_id):

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            SELECT
                StoredFileName,
                OriginalFileName
            FROM dbo.SharedFiles
            WHERE FileId = ?
            """,
            (
                file_id,
            )
        )

        file = cursor.fetchone()

    except Exception as e:

        return (
            "File Error. Check server configuration.",
            500
        )


    if not file:

        return "File not found", 404


    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        file.StoredFileName,
        as_attachment=True,
        download_name=file.OriginalFileName
    )


# =========================================================
# DATABASE
# =========================================================

@app.route(
    "/database",
    methods=["GET"]
)
def database():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    if not is_admin():

        return (
            "Access Denied - Admin Only",
            403
        )


    cursor = conn.cursor()


    cursor.execute(
        """
        SELECT *
        FROM dbo.Users
        """
    )


    users = cursor.fetchall()


    return render_template(
        "database.html",
        users=users
    )


# =========================================================
# NOTIFICATION
# =========================================================

@app.route(
    "/notification",
    methods=["GET", "POST"]
)
def notification():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    return render_template(
        "notification.html"
    )


# =========================================================
# ADMIN
# =========================================================

@app.route(
    "/admin",
    methods=["GET"]
)
def admin():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    if not is_admin():

        return (
            "Access Denied - Admin Only",
            403
        )


    cursor = conn.cursor()


    cursor.execute(
        """
        SELECT *
        FROM dbo.Users
        """
    )


    users = cursor.fetchall()


    return render_template(
        "admin.html",
        users=users
    )


# =========================================================
# SUMMARY PAGE
# =========================================================

@app.route(
    "/summary",
    methods=["GET", "POST"]
)
def summary():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    meeting_code = get_meeting_code()

    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            SELECT
                SummaryID,
                MeetingCode,
                UserName,
                SummaryText,
                ActionItems,
                CreatedAt
            FROM dbo.MeetingSummaries
            WHERE MeetingCode = ?
            ORDER BY SummaryID DESC
            """,
            (
                meeting_code,
            )
        )

        summaries = cursor.fetchall()


        cursor.execute(
            """
            SELECT
                UserName,
                Message,
                SentAt
            FROM dbo.ChatMessages
            WHERE MeetingCode = ?
            ORDER BY MessageID ASC
            """,
            (
                meeting_code,
            )
        )

        messages = cursor.fetchall()

    except Exception as e:

        return (
            "Summary Load Error. Check server configuration.",
            500
        )


    return render_template(
        "summary.html",
        summaries=summaries,
        messages=messages,
        meeting_code=meeting_code
    )


# =========================================================
# GENERATE SUMMARY
# =========================================================

@app.route(
    "/generate_summary",
    methods=["POST"]
)
def generate_summary():

    if not is_logged_in():

        return jsonify({
            "success": False,
            "message": "Please login first."
        })


    meeting_code = get_meeting_code()

    username = session["username"]

    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            SELECT
                UserName,
                Message
            FROM dbo.ChatMessages
            WHERE MeetingCode = ?
            ORDER BY MessageID ASC
            """,
            (
                meeting_code,
            )
        )

        messages = cursor.fetchall()

    except Exception as e:

        return jsonify({
            "success": False,
            "message": "Server error. Check server configuration."
        })


    if not messages:

        return jsonify({
            "success": False,
            "message":
                "No chat messages available for this meeting."
        })


    message_texts = [
        str(row.Message)
        for row in messages
    ]


    unique_messages = list(
        dict.fromkeys(message_texts)
    )


    important_messages = (
        unique_messages[-10:]
    )


    summary_text = (
        "Meeting discussion summary: "
        + " ".join(important_messages)
    )


    action_keywords = [
        "todo",
        "task",
        "action",
        "need to",
        "should",
        "will",
        "complete",
        "finish",
        "submit",
        "prepare"
    ]


    action_items = []


    for message in unique_messages:

        lower_message = message.lower()


        for keyword in action_keywords:

            if keyword in lower_message:

                action_items.append(
                    message
                )

                break


    if action_items:

        action_text = "\n".join(
            action_items[-10:]
        )

    else:

        action_text = (
            "No specific action items detected."
        )


    try:

        cursor.execute(
            """
            INSERT INTO dbo.MeetingSummaries
            (
                MeetingCode,
                UserName,
                SummaryText,
                ActionItems
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                meeting_code,
                username,
                summary_text,
                action_text
            )
        )

        conn.commit()

    except Exception as e:

        conn.rollback()

        return jsonify({
            "success": False,
            "message": "Server error. Check server configuration."
        })


    return jsonify({
        "success": True,
        "message":
            "Meeting summary generated successfully.",
        "summary": summary_text,
        "action_items": action_text
    })


# =========================================================
# VIEW SUMMARY
# =========================================================

@app.route(
    "/summary/<int:summary_id>",
    methods=["GET"]
)
def view_summary(summary_id):

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    cursor = conn.cursor()


    try:

        cursor.execute(
            """
            SELECT
                SummaryID,
                MeetingCode,
                UserName,
                SummaryText,
                ActionItems,
                CreatedAt
            FROM dbo.MeetingSummaries
            WHERE SummaryID = ? AND MeetingCode = ?
            """,
            (
                summary_id, get_meeting_code(),
            )
        )

        summary_data = cursor.fetchone()

    except Exception as e:

        return (
            "Summary Error. Check server configuration.",
            500
        )


    if not summary_data:

        return "Summary not found", 404


    return render_template(
        "summary_view.html",
        summary=summary_data
    )


# =========================================================
# ACCOUNT
# =========================================================

@app.route(
    "/account",
    methods=["GET", "POST"]
)
def account():

    if not is_logged_in():

        return redirect(
            url_for("login")
        )


    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        password = request.form.get(
            "password",
            ""
        )


        # Only the signed-in user can update their own account.
        username = session["username"]
        if not password:
            return "Password is required", 400


        cursor = conn.cursor()


        try:

            # IMPORTANT:
            # ConfirmPassword column does NOT exist.
            # Only Password is updated.

            cursor.execute(
                """
                UPDATE dbo.Users
                SET Password = ?
                WHERE UserName = ?
                """,
                (
                    generate_password_hash(password),
                    username
                )
            )

            conn.commit()

        except Exception as e:

            conn.rollback()

            return (
                "Account Update Error. Check server configuration.",
                500
            )


        return redirect(
            url_for("login")
        )


    return render_template(
        "account.html"
    )


# =========================================================
# ERROR HANDLERS
# =========================================================

@app.errorhandler(404)
def page_not_found(error):

    return (
        "Page not found",
        404
    )


@app.errorhandler(405)
def method_not_allowed(error):

    return (
        "Method Not Allowed. "
        "Please check the form method and Flask route.",
        405
    )




# =========================================================
# SOCKET.IO - WHITEBOARD COMPATIBILITY EVENTS
# Compatible with static/whiteboard.js
# =========================================================

@socketio.on("draw_update")
def handle_draw_update(data):

    if not is_logged_in():
        return

    if not isinstance(data, dict):
        return

    meeting_code = str(
        get_meeting_code()
    ).strip().upper()

    if not meeting_code:
        meeting_code = "GENERAL"

    # Ensure this socket is in the correct meeting room, even when
    # the current whiteboard.js does not send join_whiteboard first.
    join_room(meeting_code)

    payload = dict(data)
    payload["sender"] = request.sid

    emit(
        "draw_update",
        payload,
        room=meeting_code,
        include_self=False
    )


@socketio.on("clear_board")
def handle_clear_board(data):

    if not is_logged_in():
        return

    if not isinstance(data, dict):
        data = {}

    meeting_code = str(
        get_meeting_code()
    ).strip().upper()

    if not meeting_code:
        meeting_code = "GENERAL"

    join_room(meeting_code)

    emit(
        "clear_board",
        {
            "sender": request.sid,
            "meeting_code": meeting_code
        },
        room=meeting_code,
        include_self=False
    )


# =========================================================
# RUN APPLICATION
# =========================================================

if __name__ == "__main__":

    print("=" * 60)

    print(
        "WHITEBOARD APPLICATION STARTING..."
    )

    print("=" * 60)

    print(
        "Database: whiteboard web app"
    )

    print(
        "Open: http://127.0.0.1:5000"
    )

    print("=" * 60)


    socketio.run(
        app,
        host="127.0.0.1",
        port=5000,
        debug=False,
        allow_unsafe_werkzeug=True
    )
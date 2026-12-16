import os
import secrets
import hashlib
import time

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from security import (
    init_security,
    is_account_locked,
    record_failed_attempt,
    reset_login_attempts,
    SESSION_TIMEOUT
)

from functools import wraps
from hmac import compare_digest

from datetime import datetime, timedelta
from flask import send_file

from reports import (
    MALAYSIA_TZ,
    generate_report,
    export_csv,
    export_pdf
)

from flask import (
    Flask,
    render_template,
    jsonify,
    redirect,
    url_for,
    request,
    flash,
    abort,
    session
)

from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    login_required,
    logout_user,
    current_user
)

from dotenv import load_dotenv

from ssh_monitor import get_all_workstations, test_ssh_connection

from database import (
    init_database,
    get_workstations,
    get_monitoring_history,
    get_last_collection_times,
    get_managed_workstations,
    add_workstation,
    update_workstation,
    archive_workstation,
    set_workstation_monitoring,
    get_workstation_by_id
)

from alerts import (
    get_alerts,
    get_active_alert_count,
    resolve_all_alerts_for_workstation,
    RAM_WARNING,
    RAM_CRITICAL,
    DISK_WARNING,
    DISK_CRITICAL,
    CPU_WARNING,
    CPU_CRITICAL
)

from users import (
    init_users,
    authenticate_user,
    get_user_by_id,
    get_all_users,
    create_user,
    update_user_role,
    delete_user,
    record_login_activity,
    get_login_logs,
    change_user_password
)

from notifications import (
    init_notifications,
    get_notification_settings,
    save_notification_settings,
    get_notification_logs,
    ALERT_TYPES
)


# ==========================================
# APPLICATION CONFIGURATION
# ==========================================

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

init_database()
init_users()
init_notifications()

init_security()

limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://"
)

app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024

# ==========================================
# LOGIN MANAGER
# ==========================================

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"


# ==========================================
# USER ACCOUNT MODEL
# ==========================================

class User(UserMixin):

    def __init__(self, user_data):

        self.id = str(user_data["id"])
        self.username = user_data["username"]
        self.role = user_data["role"]
        self.email = user_data.get("email") or ""

        self.session_version = hashlib.sha256(
            user_data["password_hash"].encode("utf-8")
        ).hexdigest()


@login_manager.user_loader
def load_user(user_id):

    if not user_id.isdecimal():
        return None

    user_data = get_user_by_id(int(user_id))

    if not user_data:
        return None

    user = User(user_data)

    saved_version = session.get("session_version", "")

    if not compare_digest(
        saved_version,
        user.session_version
    ):

        session.clear()

        return None

    return user


# ==========================================
# ADMIN ACCESS CONTROL
# ==========================================

def admin_required(function):

    @wraps(function)
    @login_required
    def decorated_function(*args, **kwargs):

        if current_user.role != "Admin":

            abort(403)

        return function(*args, **kwargs)

    return decorated_function


# ==========================================
# USER MANAGEMENT FORM SECURITY
# ==========================================

@app.context_processor
def inject_csrf_token():

    if "csrf_token" not in session:

        session["csrf_token"] = secrets.token_hex(32)

    return {
        "csrf_token": session["csrf_token"]
    }


def verify_csrf():

    expected = session.get("csrf_token", "")
    supplied = request.form.get("csrf_token", "")

    if not expected or not compare_digest(
        expected.encode("utf-8"),
        supplied.encode("utf-8")
    ):

        abort(400)


# ==========================================
# SECURE LOGIN PAGE
# ==========================================

@app.route("/login", methods=["GET", "POST"])
@limiter.limit(
    "20 per minute",
    methods=["POST"]
)
def login():

    if current_user.is_authenticated:

        return redirect(url_for("home"))

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        if not username or len(username) > 64 or len(password) > 128:

            flash("Invalid username or password.")

            return render_template("login.html")

        # Check temporary account lockout
        if is_account_locked(username):

            record_login_activity(
                username,
                "Login Blocked"
            )

            flash(
                "Too many failed login attempts. "
                "Please try again later."
            )

            return render_template("login.html")

        # Authenticate user
        user_data = authenticate_user(
            username,
            password
        )

        if user_data:

            reset_login_attempts(username)

            session.clear()

            user = User(user_data)

            login_user(user)

            session["session_version"] = user.session_version

            session["last_activity"] = int(time.time())

            record_login_activity(
                username,
                "Login Successful"
            )

            return redirect(url_for("home"))

        # Record failed login
        record_login_activity(
            username,
            "Login Failed"
        )

        locked = record_failed_attempt(username)

        if locked:

            record_login_activity(
                username,
                "Account Temporarily Locked"
            )

            flash(
                "Too many failed login attempts. "
                "Please try again in 15 minutes."
            )

        else:

            flash("Invalid username or password.")

    return render_template("login.html")


# ==========================================
# LOGOUT
# ==========================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    record_login_activity(
        current_user.username,
        "Logout"
    )

    logout_user()
    session.clear()

    return redirect(url_for("login"))


# ==========================================
# LIVE DASHBOARD
# ==========================================

@app.route("/")
@login_required
def home():

    return render_template(
        "index.html",
        thresholds={
            "cpu_warning": CPU_WARNING,
            "cpu_critical": CPU_CRITICAL,
            "ram_warning": RAM_WARNING,
            "ram_critical": RAM_CRITICAL,
            "disk_warning": DISK_WARNING,
            "disk_critical": DISK_CRITICAL
        }
    )


# ==========================================
# WORKSTATION MONITORING API
# ==========================================

@app.route("/api/workstations")
@login_required
def workstation_api():

    workstations = get_all_workstations()

    last_collected = get_last_collection_times()

    for ws in workstations:

        ws["last_collected"] = last_collected.get(ws["name"])

    return jsonify(workstations)


# ==========================================
# ==========================================
# WORKSTATION INVENTORY
# ==========================================

@app.route("/inventory")
@login_required
def inventory_page():
    return render_template("inventory.html")


@app.route("/api/inventory")
@login_required
def inventory_api():
    from ssh_monitor import get_all_inventory
    return jsonify(get_all_inventory())

# MONITORING HISTORY PAGE
# ==========================================

@app.route("/history")
@login_required
def history():

    return render_template(
        "history.html",
        workstations=get_workstations()
    )


# ==========================================
# HISTORICAL MONITORING API
# ==========================================

@app.route("/api/history")
@login_required
def history_api():

    workstation = request.args.get(
        "workstation", ""
    )

    records = get_monitoring_history(
        workstation,
        limit=100
    )

    return jsonify(records)


# ==========================================
# ALERTS PAGE
# ==========================================

@app.route("/alerts")
@login_required
def alerts_page():

    return render_template("alerts.html")


# ==========================================
# ALERTS API
# ==========================================

@app.route("/api/alerts")
@login_required
def alerts_api():

    return jsonify(get_alerts())


# ==========================================
# ACTIVE ALERT COUNTER
# ==========================================

@app.route("/api/alerts/count")
@login_required
def alerts_count_api():

    return jsonify({
        "count": get_active_alert_count()
    })


# ==========================================
# USER MANAGEMENT PAGE
# ==========================================

@app.route("/users")
@admin_required
def users_page():

    return render_template(
        "users.html",
        users=get_all_users()
    )


# ==========================================
# CREATE USER ACCOUNT
# ==========================================

@app.route("/users/create", methods=["POST"])
@admin_required
def create_user_route():

    verify_csrf()

    username = request.form.get("username", "")
    password = request.form.get("password", "")
    role = request.form.get("role", "Viewer")
    email = request.form.get("email", "")

    success, message = create_user(
        username,
        password,
        role,
        email
    )

    flash(
        message,
        "success" if success else "error"
    )

    return redirect(url_for("users_page"))


# ==========================================
# UPDATE USER ROLE
# ==========================================

@app.route(
    "/users/<int:user_id>/role",
    methods=["POST"]
)
@admin_required
def update_user_role_route(user_id):

    verify_csrf()

    if str(user_id) == current_user.id:

        flash(
            "You cannot change your own role.",
            "error"
        )

        return redirect(url_for("users_page"))

    new_role = request.form.get("role", "")

    success, message = update_user_role(
        user_id,
        new_role
    )

    flash(
        message,
        "success" if success else "error"
    )

    return redirect(url_for("users_page"))


# ==========================================
# DELETE USER ACCOUNT
# ==========================================

@app.route(
    "/users/<int:user_id>/delete",
    methods=["POST"]
)
@admin_required
def delete_user_route(user_id):

    verify_csrf()

    if str(user_id) == current_user.id:

        flash(
            "You cannot delete your own account.",
            "error"
        )

        return redirect(url_for("users_page"))

    success, message = delete_user(user_id)

    flash(
        message,
        "success" if success else "error"
    )

    return redirect(url_for("users_page"))


# ==========================================
# LOGIN ACTIVITY PAGE
# ==========================================

@app.route("/login-activity")
@admin_required
def login_activity():

    return render_template(
        "login_activity.html",
        logs=get_login_logs()
    )


# ==========================================


# ==========================================
# NOTIFICATION SETTINGS
# ==========================================

@app.route("/notification-settings", methods=["GET", "POST"])
@login_required
def notification_settings_page():

    if request.method == "POST":
        verify_csrf()
        data = {
            "email_enabled": bool(request.form.get("email_enabled")),
            "cpu_enabled": bool(request.form.get("cpu_enabled")),
            "ram_enabled": bool(request.form.get("ram_enabled")),
            "disk_enabled": bool(request.form.get("disk_enabled")),
            "offline_enabled": bool(request.form.get("offline_enabled")),
            "recovered_enabled": bool(request.form.get("recovered_enabled")),
        }
        save_notification_settings(int(current_user.id), data)
        flash("Notification settings saved.", "success")
        return redirect(url_for("notification_settings_page"))

    settings = get_notification_settings(int(current_user.id))
    logs = get_notification_logs(limit=50) if current_user.role == "Admin" else []
    return render_template(
        "notification_settings.html",
        settings=settings,
        alert_types=ALERT_TYPES,
        notification_logs=logs
    )
# ==========================================
# WORKSTATION MANAGEMENT (ADMIN)
# ==========================================

@app.route("/workstations")
@login_required
def workstations_page():
    q = request.args.get("q", "").strip()
    workstations = get_managed_workstations(q)
    total = len(workstations)
    online = len([w for w in workstations if w.get("status") == "Online"])
    offline = len([w for w in workstations if w.get("status") == "Offline"])
    return render_template(
        "workstations.html",
        workstations=workstations,
        total=total,
        online=online,
        offline=offline,
        q=q
    )


@app.route("/workstations/add", methods=["POST"])
@admin_required
def add_workstation_route():
    verify_csrf()
    name = request.form.get("name", "")
    ssh_alias = request.form.get("ssh_alias", "")
    description = request.form.get("description", "")
    success, message, _wid = add_workstation(name, ssh_alias, description)
    if success:
        ok, test_msg = test_ssh_connection(ssh_alias.strip())
        if ok:
            message = f"{message} SSH test: {test_msg}"
        else:
            message = f"{message} SSH test failed: {test_msg}. You can fix the SSH config and use Test."
    flash(message, "success" if success else "error")
    return redirect(url_for("workstations_page"))


@app.route("/workstations/<int:ws_id>/edit", methods=["POST"])
@admin_required
def edit_workstation_route(ws_id):
    verify_csrf()
    name = request.form.get("name", "")
    ssh_alias = request.form.get("ssh_alias", "")
    description = request.form.get("description", "")
    success, message = update_workstation(ws_id, name, ssh_alias, description)
    flash(message, "success" if success else "error")
    return redirect(url_for("workstations_page"))


@app.route("/workstations/<int:ws_id>/delete", methods=["POST"])
@admin_required
def delete_workstation_route(ws_id):
    verify_csrf()
    ws = get_workstation_by_id(ws_id)
    if ws is None:
        flash("Workstation not found.", "error")
        return redirect(url_for("workstations_page"))
    success, message = archive_workstation(ws_id)
    if success:
        resolve_all_alerts_for_workstation(ws["name"])
    flash(message, "success" if success else "error")
    return redirect(url_for("workstations_page"))


@app.route("/workstations/<int:ws_id>/toggle-monitoring", methods=["POST"])
@admin_required
def toggle_workstation_monitoring_route(ws_id):
    verify_csrf()
    ws = get_workstation_by_id(ws_id)
    if ws is None:
        flash("Workstation not found.", "error")
        return redirect(url_for("workstations_page"))
    enable = request.form.get("enabled") == "1"
    success, message = set_workstation_monitoring(ws_id, enable)
    if success and not enable:
        resolve_all_alerts_for_workstation(ws["name"])
        message = "Monitoring disabled."
    elif success:
        message = "Monitoring enabled."
    flash(message, "success" if success else "error")
    return redirect(url_for("workstations_page"))


@app.route("/workstations/<int:ws_id>/test", methods=["POST"])
@admin_required
def test_workstation_route(ws_id):
    verify_csrf()
    ws = get_workstation_by_id(ws_id)
    if ws is None:
        return jsonify({"ok": False, "message": "Workstation not found."}), 404
    ok, message = test_ssh_connection(ws["ssh_alias"])
    return jsonify({"ok": ok, "message": message})

# ACCESS DENIED
# ==========================================

@app.errorhandler(403)
def access_denied(error):

    return (
        "<h1>403 - Access Denied</h1>"
        "<p>You do not have permission to access "
        "this page.</p>"
        '<a href="/">Return to Dashboard</a>',
        403
    )


# ==========================================
# START FLASK APPLICATION
# ==========================================

# ==========================================
# REPORT FILTERS
# ==========================================

def get_report_filters():

    today = datetime.now(MALAYSIA_TZ).date()

    workstation = request.args.get(
        "workstation", "all"
    )

    start_date = request.args.get(
        "start_date",
        (today - timedelta(days=6)).isoformat()
    )

    end_date = request.args.get(
        "end_date",
        today.isoformat()
    )

    valid_names = [
        ws["name"] for ws in get_workstations()
    ]

    if workstation != "all" and workstation not in valid_names:
        raise ValueError("Invalid workstation.")

    start = datetime.strptime(start_date, "%Y-%m-%d").date()
    end = datetime.strptime(end_date, "%Y-%m-%d").date()

    if start > end:
        raise ValueError("Start date cannot be after end date.")

    if (end - start).days > 365:
        raise ValueError("Please select a maximum range of 366 days.")

    return workstation, start_date, end_date


# ==========================================
# REPORTS PAGE
# ==========================================

@app.route("/reports")
@login_required
def reports_page():

    today = datetime.now(MALAYSIA_TZ).date()

    return render_template(
        "reports.html",
        workstations=get_workstations(),
        start_date=(today - timedelta(days=6)).isoformat(),
        end_date=today.isoformat()
    )


# ==========================================
# REPORT GENERATION API
# ==========================================

@app.route("/api/reports")
@login_required
def reports_api():

    try:

        workstation, start_date, end_date = get_report_filters()

        report = generate_report(
            workstation,
            start_date,
            end_date
        )

        return jsonify(report)

    except ValueError as error:

        return jsonify({
            "error": str(error)
        }), 400


# ==========================================
# DOWNLOAD CSV REPORT
# ==========================================

@app.route("/reports/export/csv")
@login_required
def download_csv():

    try:

        workstation, start_date, end_date = get_report_filters()

        report = generate_report(
            workstation,
            start_date,
            end_date
        )

        return send_file(
            export_csv(report),
            mimetype="text/csv",
            as_attachment=True,
            download_name=f"monitoring_{start_date}_{end_date}.csv"
        )

    except ValueError as error:

        return str(error), 400


# ==========================================
# DOWNLOAD PDF REPORT
# ==========================================

@app.route("/reports/export/pdf")
@login_required
def download_pdf():

    try:

        workstation, start_date, end_date = get_report_filters()

        report = generate_report(
            workstation,
            start_date,
            end_date
        )

        return send_file(
            export_pdf(report),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"monitoring_{start_date}_{end_date}.pdf"
        )

    except ValueError as error:

        return str(error), 400
# ==========================================
# AUTOMATIC SESSION TIMEOUT
# ==========================================

@app.before_request
def check_session_timeout():

    if not current_user.is_authenticated:

        return

    current_time = int(time.time())

    last_activity = session.get("last_activity")

    if last_activity is None:

        session["last_activity"] = current_time

        return

    if current_time - last_activity >= SESSION_TIMEOUT:

        username = current_user.username

        record_login_activity(
            username,
            "Session Expired"
        )

        logout_user()

        session.clear()

        if request.path.startswith("/api/"):

            return jsonify({
                "error": "Session expired."
            }), 401

        flash(
            "Your session has expired. "
            "Please log in again."
        )

        return redirect(url_for("login"))

    # Background monitoring requests must not
    # extend the session lifetime.

    if not request.path.startswith(
        ("/api/", "/static/")
    ):

        session["last_activity"] = current_time

# ==========================================
# GLOBAL CSRF PROTECTION
# ==========================================

@app.before_request
def enforce_csrf_protection():

    if request.method in ("POST", "PUT", "PATCH", "DELETE"):

        verify_csrf()


# ==========================================
# BAD REQUEST ERROR HANDLER
# ==========================================

@app.errorhandler(400)
def bad_request(error):

    return (
        "<h1>400 - Bad Request</h1>"
        "<p>The request could not be processed. "
        "Please refresh the page and try again.</p>"
        '<a href="/">Return to Dashboard</a>',
        400
    )

# ==========================================
# HTTP SECURITY HEADERS
# ==========================================

@app.after_request
def add_security_headers(response):

    response.headers["X-Content-Type-Options"] = "nosniff"

    response.headers["X-Frame-Options"] = "DENY"

    response.headers["Referrer-Policy"] = "no-referrer"

    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )

    response.headers["Cache-Control"] = (
        "no-store, no-cache, must-revalidate"
    )

    return response


# ==========================================
# TOO MANY REQUESTS ERROR
# ==========================================

@app.errorhandler(429)
def too_many_requests(error):

    return (
        "<h1>429 - Too Many Requests</h1>"
        "<p>Please wait before trying again.</p>"
        '<a href="/login">Return to Login</a>',
        429
    )

# ==========================================
# CHANGE PASSWORD PAGE
# ==========================================

@app.route("/change-password", methods=["GET", "POST"])
@login_required
@limiter.limit(
    "5 per 15 minutes",
    methods=["POST"],
    key_func=lambda: current_user.get_id()
)
def change_password_page():

    if request.method == "POST":

        current_password = request.form.get(
            "current_password", ""
        )

        new_password = request.form.get(
            "new_password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not all([
            current_password,
            new_password,
            confirm_password
        ]):

            flash(
                "Please complete all fields.",
                "error"
            )

        elif new_password != confirm_password:

            flash(
                "New passwords do not match.",
                "error"
            )

        else:

            success, message = change_user_password(
                int(current_user.id),
                current_password,
                new_password
            )

            if success:

                logout_user()

                session.clear()

                flash(
                    "Password changed successfully. "
                    "Please log in with your new password."
                )

                return redirect(url_for("login"))

            record_login_activity(
                current_user.username,
                "Password Change Failed"
            )

            flash(message, "error")

    return render_template("change_password.html")

# ==========================================
# CUSTOM ERROR PAGES
# ==========================================

ERROR_PAGES = {
    400: (
        "Bad Request",
        "The request could not be processed. "
        "Please refresh the page and try again."
    ),
    403: (
        "Access Denied",
        "You do not have permission to access "
        "this page. Please contact your administrator."
    ),
    404: (
        "Page Not Found",
        "The page you are looking for does not exist "
        "or may have been moved."
    ),
    429: (
        "Too Many Requests",
        "You have submitted too many requests. "
        "Please wait before trying again."
    ),
    500: (
        "Internal Server Error",
        "An unexpected system error occurred. "
        "Please try again later or contact your administrator."
    )
}


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(429)
@app.errorhandler(500)
def handle_custom_error(error):

    error_code = error.code

    error_title, error_message = ERROR_PAGES[error_code]

    response = error.get_response()

    # Return JSON for API requests
    if request.path.startswith("/api/"):

        response.set_data(
            app.json.dumps({
                "code": error_code,
                "error": error_title,
                "message": error_message
            })
        )

        response.content_type = "application/json"

        return response

    # Return custom HTML for website requests
    response.set_data(
        render_template(
            "error.html",
            error_code=error_code,
            error_title=error_title,
            error_message=error_message
        )
    )

    response.content_type = "text/html; charset=utf-8"

    return response

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )

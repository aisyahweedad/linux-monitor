import os
import secrets

from functools import wraps
from hmac import compare_digest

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

from ssh_monitor import get_all_workstations

from database import (
    get_workstations,
    get_monitoring_history
)

from alerts import (
    get_alerts,
    get_active_alert_count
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
    get_login_logs
)


# ==========================================
# APPLICATION CONFIGURATION
# ==========================================

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

init_users()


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


@login_manager.user_loader
def load_user(user_id):

    if not user_id.isdecimal():
        return None

    user_data = get_user_by_id(int(user_id))

    if user_data:
        return User(user_data)

    return None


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
# LOGIN PAGE
# ==========================================

@app.route("/login", methods=["GET", "POST"])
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

        user_data = authenticate_user(
            username,
            password
        )

        if user_data:

            session.clear()

            login_user(User(user_data))

            record_login_activity(
                username,
                "Login Successful"
            )

            return redirect(url_for("home"))

        record_login_activity(
            username,
            "Login Failed"
        )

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

    return render_template("index.html")


# ==========================================
# WORKSTATION MONITORING API
# ==========================================

@app.route("/api/workstations")
@login_required
def workstation_api():

    return jsonify(get_all_workstations())


# ==========================================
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

    success, message = create_user(
        username,
        password,
        role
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

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
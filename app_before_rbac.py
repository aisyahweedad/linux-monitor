import os
import hmac

from flask import (
    Flask,
    render_template,
    jsonify,
    redirect,
    url_for,
    request,
    flash
)

from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    login_required,
    logout_user,
    current_user
)

from werkzeug.security import check_password_hash
from dotenv import load_dotenv

from ssh_monitor import get_all_workstations
from database import get_workstations, get_monitoring_history
from alerts import get_alerts, get_active_alert_count


# ==========================================
# APPLICATION CONFIGURATION
# ==========================================

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


# ==========================================
# LOGIN MANAGER
# ==========================================

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"


# ==========================================
# ADMINISTRATOR ACCOUNT
# ==========================================

class User(UserMixin):

    def __init__(self, username):
        self.id = username


@login_manager.user_loader
def load_user(user_id):

    admin_username = os.environ["ADMIN_USERNAME"]

    if user_id == admin_username:
        return User(user_id)

    return None


# ==========================================
# LOGIN PAGE
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        admin_username = os.environ["ADMIN_USERNAME"]
        password_hash = os.environ["ADMIN_PASSWORD_HASH"]

        if (
            hmac.compare_digest(
                username.encode("utf-8"),
                admin_username.encode("utf-8")
            )
            and check_password_hash(password_hash, password)
        ):

            login_user(User(username))

            return redirect(url_for("home"))

        flash("Invalid username or password.")

    return render_template("login.html")


# ==========================================
# PROTECTED DASHBOARD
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
# LOGOUT
# ==========================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()

    return redirect(url_for("login"))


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

    workstation = request.args.get("workstation", "")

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
# ACTIVE ALERT COUNTER API
# ==========================================

@app.route("/api/alerts/count")
@login_required
def alerts_count_api():

    return jsonify({
        "count": get_active_alert_count()
    })


# ==========================================
# START FLASK APPLICATION
# ==========================================

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
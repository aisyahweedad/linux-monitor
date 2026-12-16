from flask import Flask, render_template, jsonify
from ssh_monitor import get_all_workstations

app = Flask(__name__)


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/workstations")
def workstation_api():
    return jsonify(get_all_workstations())


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
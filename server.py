from waitress import serve
from app import app


# ==========================================
# PRODUCTION WEB SERVER
# ==========================================

if __name__ == "__main__":

    print("=" * 55)
    print("LINUX WORKSTATION MONITORING SYSTEM")
    print("=" * 55)
    print("Server: Waitress")
    print("Host: 127.0.0.1")
    print("Port: 5000")
    print("Status: Starting server...")
    print("=" * 55)

    serve(
        app,
        host="127.0.0.1",
        port=5000,
        threads=4
    )
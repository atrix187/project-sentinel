from flask import Flask, render_template, jsonify
import sqlite3
import os
import sys
from pathlib import Path

# Add project root to path so we can import config
BASE_DIR = Path(__file__).parent.parent.resolve()
sys.path.append(str(BASE_DIR))

from agent.config import get_data_dir

app = Flask(__name__)

_db_path = None

def _get_db_path():
    global _db_path
    if _db_path is None:
        _db_path = get_data_dir() / "sentinel.db"
    return _db_path

def get_db_connection():
    conn = sqlite3.connect(_get_db_path())
    conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    return conn

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/events")
def api_events():
    try:
        with get_db_connection() as conn:
            events = conn.execute("SELECT * FROM events ORDER BY timestamp DESC LIMIT 50").fetchall()
            return jsonify([dict(e) for e in events])
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/stats")
def api_stats():
    try:
        with get_db_connection() as conn:
            # Proc stats
            proc_count = conn.execute("SELECT COUNT(DISTINCT name) FROM known_processes").fetchone()[0]
            new_procs = conn.execute("SELECT COUNT(*) FROM known_processes WHERE first_seen >= strftime('%s', 'now', '-1 day')").fetchone()[0]
            
            # Net stats
            ip_count = conn.execute("SELECT COUNT(DISTINCT ip) FROM known_ips").fetchone()[0]
            new_ips = conn.execute("SELECT COUNT(*) FROM known_ips WHERE first_seen >= strftime('%s', 'now', '-1 day')").fetchone()[0]
            
            # Input stats
            input_row = conn.execute("SELECT AVG(avg_wpm) FROM input_rhythm").fetchone()
            avg_wpm = input_row[0] if input_row[0] else 0.0
            
            return jsonify({
                "processes": {"total_known": proc_count, "new_24h": new_procs},
                "network": {"total_ips": ip_count, "new_24h": new_ips},
                "input": {"avg_wpm": round(avg_wpm, 1)}
            })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/alerts")
def api_alerts():
    try:
        with get_db_connection() as conn:
            alerts = conn.execute("SELECT * FROM alerts ORDER BY timestamp DESC LIMIT 50").fetchall()
            return jsonify([dict(a) for a in alerts])
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/baseline")
def api_baseline():
    try:
        with get_db_connection() as conn:
            count = conn.execute("SELECT COUNT(*) FROM feature_snapshots").fetchone()[0]
            return jsonify({"snapshots": count})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

def run_dashboard(host='127.0.0.1', port=5000):
    app.run(host=host, port=port, use_reloader=False, threaded=True)

if __name__ == "__main__":
    run_dashboard()

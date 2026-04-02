from flask import Flask, render_template, jsonify
import sqlite3
from datetime import datetime
import random  # for mock data while no AI yet

app = Flask(__name__)
DB = 'pleurotech.db'

# ── Create database on first run ──────────────────────────
def init_db():
    conn = sqlite3.connect(DB)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS scans (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            bag_num   INTEGER,
            result    TEXT,
            confidence REAL,
            timestamp TEXT
        )
    ''')
    conn.commit()
    conn.close()

# ── Helper: get DB connection ─────────────────────────────
def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

# ── Main dashboard page ───────────────────────────────────
@app.route('/')
def dashboard():
    conn = get_db()

    counts = {'Class_A': 0, 'Class_B': 0, 'Reject': 0}
    for row in conn.execute(
        'SELECT result, COUNT(*) as c FROM scans GROUP BY result'
    ):
        counts[row['result']] = row['c']

    recent = conn.execute(
        'SELECT * FROM scans ORDER BY id DESC LIMIT 10'
    ).fetchall()

    latest = conn.execute(
        'SELECT * FROM scans ORDER BY id DESC LIMIT 1'
    ).fetchone()

    conn.close()
    return render_template('dashboard.html',
                           counts=counts,
                           recent=recent,
                           latest=latest)

# ── History page ──────────────────────────────────────────
@app.route('/history')
def history():
    conn = get_db()
    all_scans = conn.execute(
        'SELECT * FROM scans ORDER BY id DESC'
    ).fetchall()
    conn.close()
    return render_template('history.html', scans=all_scans)

# ── API: latest scan (for auto-refresh on phone) ──────────
@app.route('/api/latest')
def api_latest():
    conn = get_db()
    row = conn.execute(
        'SELECT * FROM scans ORDER BY id DESC LIMIT 1'
    ).fetchone()
    conn.close()
    if row:
        return jsonify(dict(row))
    return jsonify({'result': 'No scans yet'})

# ── API: counts summary ───────────────────────────────────
@app.route('/api/counts')
def api_counts():
    conn = get_db()
    counts = {'Class_A': 0, 'Class_B': 0, 'Reject': 0}
    for row in conn.execute(
        'SELECT result, COUNT(*) as c FROM scans GROUP BY result'
    ):
        counts[row['result']] = row['c']
    conn.close()
    return jsonify(counts)

# ── API: add real scan (your AI calls this later) ─────────
@app.route('/api/scan/<int:bag>/<result>/<float:conf>')
def add_scan(bag, result, conf):
    conn = get_db()
    conn.execute(
        'INSERT INTO scans (bag_num, result, confidence, timestamp) VALUES (?,?,?,?)',
        (bag, result, conf, datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    )
    conn.commit()
    conn.close()
    return jsonify({'status': 'saved'})

# ── MOCK: add fake scan for testing without AI ────────────
@app.route('/mock')
def mock_scan():
    results = ['Class_A', 'Class_A', 'Class_A', 'Class_B', 'Reject']
    result  = random.choice(results)
    conf    = round(random.uniform(0.75, 0.99), 2)
    bag_num = random.randint(1, 20)

    conn = get_db()
    conn.execute(
        'INSERT INTO scans (bag_num, result, confidence, timestamp) VALUES (?,?,?,?)',
        (bag_num, result, conf, datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    )
    conn.commit()
    conn.close()
    return jsonify({'added': result, 'bag': bag_num, 'confidence': conf})

if __name__ == '__main__':
    init_db()
    print("PleuroTech Dashboard running!")
    print("Open browser: http://localhost:5000")
    app.run(host='0.0.0.0', port=5000, debug=True)
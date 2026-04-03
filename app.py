"""
PleuroTech — Flask Backend
Run with: python app.py
Open browser: http://localhost:5000
"""

from flask import Flask, render_template, jsonify, request
import sqlite3
import random
from datetime import datetime, timedelta

app = Flask(__name__)
DB = 'pleurotech.db'


# ─────────────────────────────────────────────
#  DATABASE SETUP
# ─────────────────────────────────────────────

def init_db():
    """Create all tables on first run."""
    conn = sqlite3.connect(DB)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS scans (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            bag_num    INTEGER,
            result     TEXT,
            confidence REAL,
            timestamp  TEXT
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS environment (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            temperature REAL,
            humidity    REAL,
            timestamp   TEXT
        )
    ''')
    conn.commit()
    conn.close()
    print("Database ready.")


def get_db():
    """Return a Row-factory connection."""
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def dict_list(rows):
    """Convert sqlite3.Row list to plain dicts."""
    return [dict(r) for r in rows]


# ─────────────────────────────────────────────
#  HELPER — counts for today
# ─────────────────────────────────────────────

def get_counts(conn):
    counts = {'Class_A': 0, 'Class_B': 0, 'Reject': 0}
    for row in conn.execute(
        "SELECT result, COUNT(*) AS c FROM scans GROUP BY result"
    ):
        counts[row['result']] = row['c']
    return counts


# ─────────────────────────────────────────────
#  PAGES
# ─────────────────────────────────────────────

@app.route('/')
def dashboard():
    conn = get_db()
    counts = get_counts(conn)
    recent = dict_list(conn.execute(
        "SELECT * FROM scans ORDER BY id DESC LIMIT 10"
    ).fetchall())
    latest = conn.execute(
        "SELECT * FROM scans ORDER BY id DESC LIMIT 1"
    ).fetchone()
    latest = dict(latest) if latest else None

    # Environment history (last 24 hrs, 9 points)
    env_rows = dict_list(conn.execute(
        "SELECT * FROM environment ORDER BY id DESC LIMIT 9"
    ).fetchall())
    env_rows.reverse()
    conn.close()
    return render_template('dashboard.html',
                           counts=counts,
                           recent=recent,
                           latest=latest,
                           env_rows=env_rows)


@app.route('/history')
def history():
    conn = get_db()
    page     = request.args.get('page', 1, type=int)
    per_page = 20
    offset   = (page - 1) * per_page

    total = conn.execute("SELECT COUNT(*) FROM scans").fetchone()[0]
    scans = dict_list(conn.execute(
        "SELECT * FROM scans ORDER BY id DESC LIMIT ? OFFSET ?",
        (per_page, offset)
    ).fetchall())
    counts = get_counts(conn)
    conn.close()

    total_pages = max(1, (total + per_page - 1) // per_page)
    return render_template('history.html',
                           scans=scans,
                           counts=counts,
                           page=page,
                           total_pages=total_pages,
                           total=total)


@app.route('/analytics')
def analytics():
    conn = get_db()
    counts = get_counts(conn)

    # 7-day trend
    trend = []
    for i in range(6, -1, -1):
        day = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
        label = (datetime.now() - timedelta(days=i)).strftime('%a')
        row = {}
        for r in conn.execute(
            "SELECT result, COUNT(*) AS c FROM scans "
            "WHERE timestamp LIKE ? GROUP BY result",
            (day + '%',)
        ):
            row[r['result']] = r['c']
        trend.append({
            'label':   label,
            'Class_A': row.get('Class_A', 0),
            'Class_B': row.get('Class_B', 0),
            'Reject':  row.get('Reject',  0)
        })

    conn.close()
    return render_template('analytics.html',
                           counts=counts,
                           trend=trend)


# ─────────────────────────────────────────────
#  JSON API  (used by auto-refresh JS)
# ─────────────────────────────────────────────

@app.route('/api/counts')
def api_counts():
    conn = get_db()
    counts = get_counts(conn)
    conn.close()
    return jsonify(counts)


@app.route('/api/latest')
def api_latest():
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM scans ORDER BY id DESC LIMIT 1"
    ).fetchone()
    conn.close()
    return jsonify(dict(row) if row else {'result': 'No scans yet'})


@app.route('/api/recent')
def api_recent():
    conn = get_db()
    rows = dict_list(conn.execute(
        "SELECT * FROM scans ORDER BY id DESC LIMIT 10"
    ).fetchall())
    conn.close()
    return jsonify(rows)


@app.route('/api/env')
def api_env():
    """Called by auto-refresh to get latest environment reading."""
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM environment ORDER BY id DESC LIMIT 1"
    ).fetchone()
    conn.close()
    if row:
        return jsonify(dict(row))
    return jsonify({'temperature': 27.4, 'humidity': 82})


@app.route('/api/trend')
def api_trend():
    """7-day grading trend data for charts."""
    conn = get_db()
    trend = []
    for i in range(6, -1, -1):
        day   = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
        label = (datetime.now() - timedelta(days=i)).strftime('%a')
        row   = {}
        for r in conn.execute(
            "SELECT result, COUNT(*) AS c FROM scans "
            "WHERE timestamp LIKE ? GROUP BY result",
            (day + '%',)
        ):
            row[r['result']] = r['c']
        trend.append({
            'label':   label,
            'Class_A': row.get('Class_A', 0),
            'Class_B': row.get('Class_B', 0),
            'Reject':  row.get('Reject',  0)
        })
    conn.close()
    return jsonify(trend)


# ─────────────────────────────────────────────
#  REAL SCAN ENDPOINT (your AI calls this)
# ─────────────────────────────────────────────

@app.route('/api/scan', methods=['POST'])
def api_scan():
    """
    POST JSON: { "bag_num": 3, "result": "Class_A", "confidence": 0.95 }
    Your Raspberry Pi AI script calls this after each scan.
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data received'}), 400

    bag_num    = data.get('bag_num', 0)
    result     = data.get('result', 'Unknown')
    confidence = data.get('confidence', 0.0)
    timestamp  = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    conn = get_db()
    conn.execute(
        "INSERT INTO scans (bag_num, result, confidence, timestamp) VALUES (?,?,?,?)",
        (bag_num, result, confidence, timestamp)
    )
    conn.commit()
    conn.close()
    return jsonify({'status': 'saved', 'result': result})


@app.route('/api/env/add', methods=['POST'])
def api_env_add():
    """
    POST JSON: { "temperature": 27.4, "humidity": 82 }
    Your DHT22 sensor script calls this periodically.
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data'}), 400

    conn = get_db()
    conn.execute(
        "INSERT INTO environment (temperature, humidity, timestamp) VALUES (?,?,?)",
        (data.get('temperature', 0),
         data.get('humidity', 0),
         datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    )
    conn.commit()
    conn.close()
    return jsonify({'status': 'saved'})


# ─────────────────────────────────────────────
#  MOCK DATA (testing only — remove for defense)
# ─────────────────────────────────────────────

@app.route('/mock')
def mock_scan():
    """Add a random fake scan result for testing."""
    results = ['Class_A', 'Class_A', 'Class_A',
               'Class_B', 'Class_B', 'Reject']
    result  = random.choice(results)
    conf    = round(random.uniform(0.75, 0.99), 2)
    bag_num = random.randint(1, 20)
    ts      = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    conn = get_db()
    conn.execute(
        "INSERT INTO scans (bag_num, result, confidence, timestamp) VALUES (?,?,?,?)",
        (bag_num, result, conf, ts)
    )
    conn.commit()
    conn.close()
    return jsonify({'added': result, 'bag': bag_num, 'confidence': conf})


@app.route('/mock/env')
def mock_env():
    """Add a random fake environment reading for testing."""
    temp = round(25 + random.uniform(0, 4), 1)
    hum  = random.randint(78, 90)
    ts   = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    conn = get_db()
    conn.execute(
        "INSERT INTO environment (temperature, humidity, timestamp) VALUES (?,?,?)",
        (temp, hum, ts)
    )
    conn.commit()
    conn.close()
    return jsonify({'temperature': temp, 'humidity': hum})


@app.route('/mock/seed')
def mock_seed():
    """Seed database with 7 days of fake data for demo."""
    conn = get_db()
    results = ['Class_A', 'Class_A', 'Class_A',
               'Class_B', 'Class_B', 'Reject']
    for i in range(6, -1, -1):
        day = datetime.now() - timedelta(days=i)
        for _ in range(random.randint(20, 35)):
            result = random.choice(results)
            ts = day.strftime('%Y-%m-%d ') + \
                 f"{random.randint(6,18):02d}:{random.randint(0,59):02d}:00"
            conn.execute(
                "INSERT INTO scans (bag_num, result, confidence, timestamp) VALUES (?,?,?,?)",
                (random.randint(1,20), result,
                 round(random.uniform(0.75,0.99),2), ts)
            )
        # env readings
        for h in range(6, 22, 2):
            ts = day.strftime('%Y-%m-%d ') + f"{h:02d}:00:00"
            conn.execute(
                "INSERT INTO environment (temperature, humidity, timestamp) VALUES (?,?,?)",
                (round(25+random.uniform(0,4),1), random.randint(78,90), ts)
            )
    conn.commit()
    conn.close()
    return jsonify({'status': 'seeded 7 days of demo data'})


# ─────────────────────────────────────────────
#  CSV EXPORT
# ─────────────────────────────────────────────

@app.route('/api/export')
def export_csv():
    """Download all scan data as a CSV file."""
    from flask import Response
    conn = get_db()
    rows = dict_list(conn.execute("SELECT * FROM scans ORDER BY id DESC").fetchall())
    conn.close()

    lines = ['id,bag_num,result,confidence,timestamp']
    for r in rows:
        lines.append(f"{r['id']},{r['bag_num']},{r['result']},{r['confidence']},{r['timestamp']}")

    csv_content = '\n'.join(lines)
    return Response(
        csv_content,
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment;filename=pleurotech_scans.csv'}
    )


# ─────────────────────────────────────────────
#  CLEAR DATA
# ─────────────────────────────────────────────

@app.route('/clear')
def clear_data():
    """Clear all scan data — useful during testing."""
    conn = get_db()
    conn.execute("DELETE FROM scans")
    conn.execute("DELETE FROM environment")
    conn.commit()
    conn.close()
    return jsonify({'status': 'all data cleared'})


# ─────────────────────────────────────────────
#  RUN
# ─────────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    print("\n" + "="*45)
    print("  PleuroTech Dashboard")
    print("  Open: http://localhost:5000")
    print("  Seed demo data: http://localhost:5000/mock/seed")
    print("="*45 + "\n")
    app.run(host='0.0.0.0', port=5000, debug=True)
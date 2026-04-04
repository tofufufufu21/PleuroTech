"""
PleuroTech — Flask Backend
Run with: python3 app.py
Open browser: http://<PI-IP>:5000

Make sure camera_stream.py is in the same folder.
"""

from flask import Flask, render_template, jsonify, request, Response
import sqlite3
import random
from datetime import datetime, timedelta

app = Flask(__name__)
DB = 'pleurotech.db'


# ─────────────────────────────────────────────
#  CAMERA STREAM  (live feed for dashboard)
# ─────────────────────────────────────────────

camera = None   # will be set when first request hits /video_feed

def get_camera():
    """Lazy-load the camera so Flask starts even if camera is unplugged."""
    global camera
    if camera is None:
        try:
            from camera_stream import CameraStream
            camera = CameraStream(index=0)
            print("Camera stream started.")
        except Exception as e:
            print(f"Camera not available: {e}")
    return camera

def generate_frames():
    """MJPEG generator — yields JPEG frames for the browser."""
    cam = get_camera()
    while True:
        if cam is None:
            # Send a blank placeholder frame if camera unavailable
            import numpy as np, cv2
            blank = np.zeros((480, 640, 3), dtype=np.uint8)
            cv2.putText(blank, "Camera unavailable", (160, 240),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (100, 100, 100), 2)
            _, jpeg = cv2.imencode('.jpg', blank)
            frame = jpeg.tobytes()
        else:
            frame = cam.get_frame()
            if frame is None:
                import time; time.sleep(0.05); continue

        yield (
            b'--frame\r\n'
            b'Content-Type: image/jpeg\r\n\r\n'
            + frame +
            b'\r\n'
        )

@app.route('/video_feed')
def video_feed():
    """Live MJPEG stream — used by dashboard <img> tag."""
    return Response(
        generate_frames(),
        mimetype='multipart/x-mixed-replace; boundary=frame'
    )


# ─────────────────────────────────────────────
#  DATABASE SETUP
# ─────────────────────────────────────────────

def init_db():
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
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def dict_list(rows):
    return [dict(r) for r in rows]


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
    total    = conn.execute("SELECT COUNT(*) FROM scans").fetchone()[0]
    scans    = dict_list(conn.execute(
        "SELECT * FROM scans ORDER BY id DESC LIMIT ? OFFSET ?",
        (per_page, offset)
    ).fetchall())
    counts   = get_counts(conn)
    conn.close()
    total_pages = max(1, (total + per_page - 1) // per_page)
    return render_template('history.html',
                           scans=scans, counts=counts,
                           page=page, total_pages=total_pages, total=total)


@app.route('/analytics')
def analytics():
    conn = get_db()
    counts = get_counts(conn)
    trend = []
    for i in range(6, -1, -1):
        day   = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
        label = (datetime.now() - timedelta(days=i)).strftime('%a')
        row   = {}
        for r in conn.execute(
            "SELECT result, COUNT(*) AS c FROM scans "
            "WHERE timestamp LIKE ? GROUP BY result", (day + '%',)
        ):
            row[r['result']] = r['c']
        trend.append({
            'label':   label,
            'Class_A': row.get('Class_A', 0),
            'Class_B': row.get('Class_B', 0),
            'Reject':  row.get('Reject',  0)
        })
    conn.close()
    return render_template('analytics.html', counts=counts, trend=trend)


# ─────────────────────────────────────────────
#  JSON API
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
    conn = get_db()
    trend = []
    for i in range(6, -1, -1):
        day   = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
        label = (datetime.now() - timedelta(days=i)).strftime('%a')
        row   = {}
        for r in conn.execute(
            "SELECT result, COUNT(*) AS c FROM scans "
            "WHERE timestamp LIKE ? GROUP BY result", (day + '%',)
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
#  REAL SCAN ENDPOINT (AI camera script calls this)
# ─────────────────────────────────────────────

@app.route('/api/scan', methods=['POST'])
def api_scan():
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
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data'}), 400
    conn = get_db()
    conn.execute(
        "INSERT INTO environment (temperature, humidity, timestamp) VALUES (?,?,?)",
        (data.get('temperature', 0), data.get('humidity', 0),
         datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    )
    conn.commit()
    conn.close()
    return jsonify({'status': 'saved'})


# ─────────────────────────────────────────────
#  MOCK / TESTING ROUTES
# ─────────────────────────────────────────────

@app.route('/mock')
def mock_scan():
    results = ['Class_A', 'Class_A', 'Class_A', 'Class_B', 'Class_B', 'Reject']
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
    conn = get_db()
    results = ['Class_A', 'Class_A', 'Class_A', 'Class_B', 'Class_B', 'Reject']
    for i in range(6, -1, -1):
        day = datetime.now() - timedelta(days=i)
        for _ in range(random.randint(20, 35)):
            result = random.choice(results)
            ts = day.strftime('%Y-%m-%d ') + \
                 f"{random.randint(6,18):02d}:{random.randint(0,59):02d}:00"
            conn.execute(
                "INSERT INTO scans (bag_num, result, confidence, timestamp) VALUES (?,?,?,?)",
                (random.randint(1, 20), result,
                 round(random.uniform(0.75, 0.99), 2), ts)
            )
        for h in range(6, 22, 2):
            ts = day.strftime('%Y-%m-%d ') + f"{h:02d}:00:00"
            conn.execute(
                "INSERT INTO environment (temperature, humidity, timestamp) VALUES (?,?,?)",
                (round(25 + random.uniform(0, 4), 1), random.randint(78, 90), ts)
            )
    conn.commit()
    conn.close()
    return jsonify({'status': 'seeded 7 days of demo data'})


# ─────────────────────────────────────────────
#  EXPORT / CLEAR
# ─────────────────────────────────────────────

@app.route('/api/export')
def export_csv():
    from flask import Response
    conn = get_db()
    rows = dict_list(conn.execute("SELECT * FROM scans ORDER BY id DESC").fetchall())
    conn.close()
    lines = ['id,bag_num,result,confidence,timestamp']
    for r in rows:
        lines.append(f"{r['id']},{r['bag_num']},{r['result']},{r['confidence']},{r['timestamp']}")
    return Response(
        '\n'.join(lines),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment;filename=pleurotech_scans.csv'}
    )


@app.route('/clear')
def clear_data():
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
    print("  Live feed: http://localhost:5000/video_feed")
    print("  Seed demo data: http://localhost:5000/mock/seed")
    print("="*45 + "\n")
    # threaded=True is required for MJPEG streaming to work
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
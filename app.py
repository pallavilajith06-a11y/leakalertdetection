import os
import random
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from functools import wraps
from math import cos, radians, sin
from pathlib import Path

import click
from flask import Flask, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "leakalert.db"
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "local-demo-change-this-secret-key")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
)

AREAS = {
    "Kengeri": (12.9141, 77.4830),
    "Kengeri Satellite Town": (12.9165, 77.4870),
    "Rajarajeshwari Nagar": (12.9274, 77.5155),
    "Kengeri Upanagara": (12.9095, 77.4930),
    "Koramangala": (12.9352, 77.6245),
    "Indiranagar": (12.9784, 77.6408),
    "Whitefield": (12.9698, 77.7500),
    "Jayanagar": (12.9250, 77.5938),
    "HSR Layout": (12.9121, 77.6446),
    "Electronic City": (12.8452, 77.6602),
    "Banashankari": (12.9255, 77.5468),
    "Vijayanagar": (12.9719, 77.5350),
    "Sector 4": (12.9784, 77.6408),
    "North District": (12.9716, 77.5946),
    "Oakwood": (12.9610, 77.6102),
    "South Junction": (12.9480, 77.6010),
    "Malleshwaram": (13.0035, 77.5700),
    "Hebbal": (13.0358, 77.5970),
    "Yelahanka": (13.1007, 77.5963),
    "Rajajinagar": (12.9911, 77.5553),
    "Basavanagudi": (12.9421, 77.5681),
    "BTM Layout": (12.9166, 77.6101),
    "Marathahalli": (12.9569, 77.7011),
    "Bellandur": (12.9257, 77.6760),
    "Mahadevapura": (12.9913, 77.6874),
    "Bommanahalli": (12.9081, 77.6238),
    "Peenya": (13.0285, 77.5197),
    "Nagawara": (13.0422, 77.6268),
    "Domlur": (12.9609, 77.6387),
    "RT Nagar": (13.0181, 77.5960),
}


def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    schema = """
    CREATE TABLE IF NOT EXISTS supervisors (
        id INTEGER PRIMARY KEY,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        full_name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        code_hash TEXT NOT NULL,
        active INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS pipelines (
        id INTEGER PRIMARY KEY,
        pipeline_code TEXT UNIQUE,
        area TEXT,
        location TEXT,
        lat REAL,
        lon REAL,
        official_status TEXT,
        pressure REAL,
        flow REAL,
        updated_at TEXT
    );
    CREATE TABLE IF NOT EXISTS repair_requests (
        id INTEGER PRIMARY KEY,
        request_code TEXT UNIQUE,
        pipeline_id INTEGER,
        engineer_name TEXT,
        engineer_id TEXT,
        previous_status TEXT,
        previous_pressure REAL,
        previous_flow REAL,
        updated_pressure REAL,
        updated_flow REAL,
        repair_note TEXT,
        status TEXT DEFAULT 'Pending Supervisor Approval',
        rejection_reason TEXT,
        submitted_at TEXT,
        reviewed_at TEXT,
        reviewed_by INTEGER
    );
    CREATE TABLE IF NOT EXISTS telemetry (
        id INTEGER PRIMARY KEY,
        pipeline_id INTEGER,
        pressure REAL,
        flow REAL,
        status TEXT,
        recorded_at TEXT
    );
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY,
        recipient_role TEXT,
        recipient_id INTEGER,
        recipient_phone TEXT,
        message TEXT,
        created_at TEXT,
        is_read INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS verification_history (
        id INTEGER PRIMARY KEY,
        request_id INTEGER,
        supervisor_id INTEGER,
        decision TEXT,
        comments TEXT,
        created_at TEXT
    );
    CREATE TABLE IF NOT EXISTS guest_bookings (
        id INTEGER PRIMARY KEY,
        booking_code TEXT UNIQUE NOT NULL,
        pipeline_id INTEGER NOT NULL,
        engineer_id TEXT NOT NULL,
        engineer_name TEXT NOT NULL,
        guest_name TEXT NOT NULL,
        guest_phone TEXT NOT NULL,
        guest_location TEXT,
        issue_description TEXT,
        status TEXT NOT NULL DEFAULT 'Booked',
        feedback_token TEXT UNIQUE NOT NULL,
        created_at TEXT NOT NULL,
        completed_at TEXT,
        verified_at TEXT
    );
    CREATE TABLE IF NOT EXISTS inspection_reports (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL,
        engineer_id TEXT NOT NULL,
        repair_work TEXT NOT NULL,
        pressure REAL NOT NULL,
        flow REAL NOT NULL,
        final_condition TEXT NOT NULL,
        remarks TEXT,
        status TEXT NOT NULL DEFAULT 'Pending Supervisor Approval',
        rejection_reason TEXT,
        submitted_at TEXT NOT NULL,
        reviewed_at TEXT,
        reviewed_by INTEGER
    );
    CREATE TABLE IF NOT EXISTS guest_feedback (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER UNIQUE NOT NULL,
        rating INTEGER NOT NULL,
        comments TEXT,
        created_at TEXT NOT NULL
    );
    """
    with db() as connection:
        connection.executescript(schema)
        notification_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(notifications)")
        }
        if "recipient_phone" not in notification_columns:
            connection.execute("ALTER TABLE notifications ADD COLUMN recipient_phone TEXT")
        if connection.execute("SELECT COUNT(*) FROM pipelines").fetchone()[0] == 0:
            samples = [
                ("PL-101", "North District", "North District sample pipeline", 12.9716, 77.5946, "Normal", 44, 178),
                ("PL-104", "Sector 4", "Sector 4 Main Trunk", 12.9784, 77.6408, "Leakage Suspected", 27, 315),
                ("PL-208", "Oakwood", "Oakwood Avenue", 12.9610, 77.6102, "Potential Leak", 36, 242),
                ("PL-509", "South Junction", "South Junction sample pipeline", 12.9480, 77.6010, "Leakage Suspected", 25, 332),
            ]
            for sample in samples:
                insert_pipeline(connection, sample)
        seed_missing_area_pipelines(connection)


def insert_pipeline(connection, pipeline):
    code, area, location, lat, lon, status, pressure, flow = pipeline
    connection.execute(
        """INSERT OR IGNORE INTO pipelines
           (pipeline_code, area, location, lat, lon, official_status, pressure, flow, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (code, area, location, lat, lon, status, pressure, flow, datetime.now(timezone.utc).isoformat()),
    )


def seed_missing_area_pipelines(connection):
    counts = {
        row["area"]: row["count"]
        for row in connection.execute("SELECT area, COUNT(*) AS count FROM pipelines GROUP BY area")
    }
    codes = []
    for row in connection.execute("SELECT pipeline_code FROM pipelines"):
        suffix = (row["pipeline_code"] or "").rsplit("-", 1)[-1]
        if suffix.isdigit():
            codes.append(int(suffix))
    next_id = max(codes, default=610) + 1
    base_readings = {
        "Normal": (44.0, 178.0),
        "Potential Leak": (36.0, 242.0),
        "Leakage Suspected": (27.0, 315.0),
    }
    for area, (latitude, longitude) in AREAS.items():
        missing = max(0, 3 - counts.get(area, 0))
        for index, status in enumerate(("Normal", "Potential Leak", "Leakage Suspected")[:missing]):
            pressure, flow = base_readings[status]
            insert_pipeline(
                connection,
                (
                    f"PL-{next_id}",
                    area,
                    f"{area} sample pipeline {index + 1}",
                    latitude + (index - 1) * 0.003,
                    longitude + (index - 1) * 0.003,
                    status,
                    pressure + random.uniform(-1, 1),
                    flow + random.uniform(-5, 5),
                ),
            )
            next_id += 1


init_db()


def supervisor_required(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        if session.get("role") != "supervisor":
            return jsonify(error="Supervisor login required."), 401
        return function(*args, **kwargs)

    return wrapped


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify(status="ok", database="SQLite connected", mode="simulated prototype")


@app.get("/api/areas")
def areas():
    return jsonify(areas=list(AREAS))


@app.get("/api/pipelines")
def pipelines():
    area = (request.args.get("area") or "").strip()
    with db() as connection:
        if area:
            rows = connection.execute(
                "SELECT * FROM pipelines WHERE area LIKE ? ORDER BY pipeline_code",
                ("%" + area + "%",),
            ).fetchall()
        else:
            rows = connection.execute("SELECT * FROM pipelines ORDER BY area, pipeline_code").fetchall()
        if area and not rows:
            return jsonify(error=f"No sample data for {area}. Try another Bangalore area."), 404

        results = []
        now = datetime.now(timezone.utc).isoformat()
        for row in rows:
            pressure = float(row["pressure"])
            flow = float(row["flow"])
            status = row["official_status"]
            if status != "Normal":
                pressure = max(20, pressure + random.uniform(-0.6, 0.6))
                flow = max(140, flow + random.uniform(-3, 3))
            pressure = round(pressure, 2)
            flow = round(flow, 2)
            route_angle = (row["id"] * 137.5) % 360
            angle = radians(route_angle)
            span = 0.0011 + (row["id"] % 4) * 0.0002
            route = [
                [row["lat"] - span * sin(angle), row["lon"] - span * cos(angle)],
                [row["lat"] + span * 0.35 * cos(angle), row["lon"] + span * 0.45 * sin(angle)],
                [row["lat"] + span * sin(angle + 0.8), row["lon"] - span * cos(angle + 0.8)],
            ]
            connection.execute(
                "UPDATE pipelines SET pressure=?, flow=?, updated_at=? WHERE id=?",
                (pressure, flow, now, row["id"]),
            )
            connection.execute(
                "INSERT INTO telemetry(pipeline_id,pressure,flow,status,recorded_at) VALUES(?,?,?,?,?)",
                (row["id"], pressure, flow, status, now),
            )
            results.append(
                {
                    "id": row["id"],
                    "pipeline_code": row["pipeline_code"],
                    "area": row["area"],
                    "location": row["location"],
                    "latitude": row["lat"],
                    "longitude": row["lon"],
                    "route_coordinates": route,
                    "pressure_psi": pressure,
                    "flow_lpm": flow,
                    "status": status,
                    "official_status": status,
                    "updated_at": now,
                    "simulated": True,
                }
            )
    return jsonify(
        area=area or "All Bangalore sample areas",
        pipelines=results,
        data_mode="simulated prototype; not physical sensor data",
    )


@app.post("/api/guest/bookings")
def create_guest_booking():
    data = request.get_json(silent=True) or {}
    pipeline_code = str(data.get("pipeline_code") or "").strip()
    engineer_id = str(data.get("engineer_id") or "").strip()
    engineer_name = str(data.get("engineer_name") or "").strip()
    guest_name = str(data.get("guest_name") or "").strip()
    guest_phone = str(data.get("guest_phone") or "").strip()
    phone_digits = re.sub(r"\D", "", guest_phone)
    if not all((pipeline_code, engineer_id, engineer_name, guest_name, guest_phone)):
        return jsonify(error="Pipeline, engineer, guest name and phone number are required."), 400
    if len(guest_name) > 80 or len(engineer_name) > 120 or len(engineer_id) > 100:
        return jsonify(error="Name or engineer details exceed the allowed length."), 400
    if len(phone_digits) < 10 or len(phone_digits) > 15:
        return jsonify(error="Enter a valid phone number with 10 to 15 digits."), 400

    with db() as connection:
        pipeline = connection.execute(
            "SELECT id,area,location FROM pipelines WHERE pipeline_code=?", (pipeline_code,)
        ).fetchone()
        if not pipeline:
            return jsonify(error="Pipeline not found. Select a pipeline from the map or sample data."), 404

        booking_code = "BK-" + uuid.uuid4().hex[:10].upper()
        feedback_token = secrets.token_urlsafe(24)
        now = datetime.now(timezone.utc).isoformat()
        guest_location = str(data.get("guest_location") or pipeline["location"]).strip()[:240]
        issue_description = str(data.get("issue_description") or "").strip()[:1000]
        connection.execute(
            """INSERT INTO guest_bookings
               (booking_code,pipeline_id,engineer_id,engineer_name,guest_name,guest_phone,
                guest_location,issue_description,feedback_token,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                booking_code,
                pipeline["id"],
                engineer_id,
                engineer_name,
                guest_name,
                guest_phone,
                guest_location,
                issue_description,
                feedback_token,
                now,
            ),
        )
    return jsonify(ok=True, booking_code=booking_code, engineer_name=engineer_name, status="Booked"), 201


@app.get("/api/engineer/bookings")
def engineer_bookings():
    engineer_id = (request.args.get("engineer_id") or "").strip()
    query = """SELECT b.id,b.booking_code,b.engineer_id,b.engineer_name,b.guest_name,b.guest_phone,
                      b.guest_location,b.issue_description,b.status,b.created_at,b.completed_at,
                      p.pipeline_code,p.area,p.location,
                      r.id AS report_id,r.status AS report_status,r.repair_work,r.pressure,r.flow,
                      r.final_condition,r.remarks,r.rejection_reason,
                      f.rating AS feedback_rating,f.comments AS feedback_comments
               FROM guest_bookings b
               JOIN pipelines p ON p.id=b.pipeline_id
               LEFT JOIN inspection_reports r ON r.id=(
                   SELECT id FROM inspection_reports WHERE booking_id=b.id ORDER BY id DESC LIMIT 1
               )
               LEFT JOIN guest_feedback f ON f.booking_id=b.id"""
    parameters = ()
    if engineer_id:
        query += " WHERE b.engineer_id=?"
        parameters = (engineer_id,)
    query += " ORDER BY b.id DESC"
    with db() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return jsonify(bookings=[dict(row) for row in rows])


@app.post("/api/engineer/bookings/<int:booking_id>/inspection")
def submit_booking_inspection(booking_id):
    data = request.get_json(silent=True) or {}
    engineer_id = str(data.get("engineer_id") or "").strip()
    repair_work = str(data.get("repair_work") or "").strip()
    final_condition = str(data.get("final_condition") or "").strip()
    remarks = str(data.get("remarks") or "").strip()[:1000]
    if not engineer_id or not repair_work or len(repair_work) > 1000:
        return jsonify(error="Engineer ID and repair work details are required."), 400
    if final_condition not in ("Repaired", "Follow-up Required"):
        return jsonify(error="Choose Repaired or Follow-up Required."), 400
    try:
        pressure = float(data.get("pressure"))
        flow = float(data.get("flow"))
    except (TypeError, ValueError):
        return jsonify(error="Enter valid final pressure and flow readings."), 400
    if not (0 <= pressure <= 300 and 0 <= flow <= 100000):
        return jsonify(error="Final pressure or flow reading is outside the allowed range."), 400

    now = datetime.now(timezone.utc).isoformat()
    with db() as connection:
        booking = connection.execute(
            "SELECT * FROM guest_bookings WHERE id=? AND engineer_id=?", (booking_id, engineer_id)
        ).fetchone()
        if not booking:
            return jsonify(error="Booking not found for this engineer."), 404
        if booking["status"] not in ("Booked", "Repair in Progress"):
            return jsonify(error="This booking is not ready for an inspection submission."), 409
        connection.execute(
            """INSERT INTO inspection_reports
               (booking_id,engineer_id,repair_work,pressure,flow,final_condition,remarks,submitted_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (booking_id, engineer_id, repair_work, pressure, flow, final_condition, remarks, now),
        )
        connection.execute(
            """UPDATE guest_bookings SET status='Pending Supervisor Approval',completed_at=?
               WHERE id=?""",
            (now, booking_id),
        )
        for supervisor in connection.execute("SELECT id FROM supervisors WHERE active=1").fetchall():
            connection.execute(
                "INSERT INTO notifications(recipient_role,recipient_id,message,created_at) VALUES(?,?,?,?)",
                (
                    "supervisor",
                    supervisor["id"],
                    f"Repair inspection for {booking['booking_code']} awaits verification.",
                    now,
                ),
            )
    return jsonify(ok=True, status="Pending Supervisor Approval"), 201


@app.get("/api/supervisor/inspection-reports")
@supervisor_required
def supervisor_inspection_reports():
    with db() as connection:
        rows = connection.execute(
            """SELECT r.id,r.booking_id,r.engineer_id,r.repair_work,r.pressure,r.flow,
                      r.final_condition,r.remarks,r.status,r.rejection_reason,r.submitted_at,
                      b.booking_code,b.engineer_name,b.guest_name,b.guest_phone,b.guest_location,
                      p.pipeline_code,p.area,p.location
               FROM inspection_reports r
               JOIN guest_bookings b ON b.id=r.booking_id
               JOIN pipelines p ON p.id=b.pipeline_id
               ORDER BY r.id DESC"""
        ).fetchall()
    return jsonify(inspection_reports=[dict(row) for row in rows])


@app.post("/api/supervisor/inspection-reports/<int:report_id>/decision")
@supervisor_required
def decide_guest_inspection(report_id):
    data = request.get_json(silent=True) or {}
    choice = data.get("decision")
    comments = str(data.get("comments") or "").strip()[:500]
    if choice not in ("approve", "reject") or (choice == "reject" and not comments):
        return jsonify(error="Choose approve/reject; rejection requires a reason."), 400

    now = datetime.now(timezone.utc).isoformat()
    with db() as connection:
        report = connection.execute(
            """SELECT r.*,b.booking_code,b.guest_name,b.guest_phone,b.engineer_name,
                      b.feedback_token,b.id AS booking_id,p.pipeline_code,p.area
               FROM inspection_reports r
               JOIN guest_bookings b ON b.id=r.booking_id
               JOIN pipelines p ON p.id=b.pipeline_id
               WHERE r.id=?""",
            (report_id,),
        ).fetchone()
        if not report:
            return jsonify(error="Inspection report not found."), 404
        if report["status"] != "Pending Supervisor Approval":
            return jsonify(error="Inspection report already reviewed."), 409

        status = "Approved" if choice == "approve" else "Rejected"
        connection.execute(
            """UPDATE inspection_reports SET status=?,rejection_reason=?,reviewed_at=?,reviewed_by=?
               WHERE id=?""",
            (status, None if choice == "approve" else comments, now, session["supervisor_id"], report_id),
        )
        if choice == "approve":
            connection.execute(
                "UPDATE guest_bookings SET status='Supervisor Verified',verified_at=? WHERE id=?",
                (now, report["booking_id"]),
            )
            connection.execute(
                """UPDATE pipelines SET official_status='Normal',pressure=?,flow=?,updated_at=?
                   WHERE id=(SELECT pipeline_id FROM guest_bookings WHERE id=?)""",
                (report["pressure"], report["flow"], now, report["booking_id"]),
            )
            feedback_url = request.url_root.rstrip("/") + "/feedback/" + report["feedback_token"]
            sms = (
                f"Hello {report['guest_name']}, your pipeline repair for {report['pipeline_code']} in "
                f"{report['area']} has been successfully completed and verified by our supervisor. "
                f"Your pipeline flow is now normal. Thank you for using LeakAlert! Please share your "
                f"feedback about Engineer {report['engineer_name']} here: {feedback_url}"
            )
            connection.execute(
                """INSERT INTO notifications
                   (recipient_role,recipient_id,recipient_phone,message,created_at)
                   VALUES(?,?,?,?,?)""",
                ("guest", report["booking_id"], report["guest_phone"], sms, now),
            )
        else:
            connection.execute(
                "UPDATE guest_bookings SET status='Repair in Progress' WHERE id=?",
                (report["booking_id"],),
            )
            feedback_url = None
            sms = None
    return jsonify(
        ok=True,
        status=status,
        feedback_url=feedback_url,
        simulated_sms=sms,
        simulated_sms_to=report["guest_phone"] if choice == "approve" else None,
    )


@app.get("/api/guest/feedback/<token>")
def get_guest_feedback(token):
    with db() as connection:
        booking = connection.execute(
            """SELECT b.id AS booking_id,b.booking_code,b.guest_name,b.engineer_name,b.status,
                      p.pipeline_code,p.area,f.rating,f.comments
               FROM guest_bookings b JOIN pipelines p ON p.id=b.pipeline_id
               LEFT JOIN guest_feedback f ON f.booking_id=b.id
               WHERE b.feedback_token=?""",
            (token,),
        ).fetchone()
    if not booking:
        return jsonify(error="Feedback link not found."), 404
    if booking["status"] not in ("Supervisor Verified", "Verified", "Feedback Received"):
        return jsonify(error="Feedback is available after supervisor verification."), 409
    return jsonify(booking=dict(booking), feedback_received=booking["status"] == "Feedback Received")


@app.post("/api/guest/feedback/<token>")
def submit_guest_feedback(token):
    data = request.get_json(silent=True) or {}
    try:
        rating = int(data.get("rating"))
    except (TypeError, ValueError):
        return jsonify(error="Choose a rating from 1 to 5."), 400
    comments = str(data.get("comments") or "").strip()[:1000]
    if rating < 1 or rating > 5:
        return jsonify(error="Choose a rating from 1 to 5."), 400
    with db() as connection:
        booking = connection.execute(
            "SELECT id,status FROM guest_bookings WHERE feedback_token=?", (token,)
        ).fetchone()
        if not booking:
            return jsonify(error="Feedback link not found."), 404
        if booking["status"] not in ("Supervisor Verified", "Verified"):
            if booking["status"] == "Feedback Received":
                return jsonify(error="Feedback has already been submitted."), 409
            return jsonify(error="Feedback is available after supervisor verification."), 409
        connection.execute(
            "INSERT INTO guest_feedback(booking_id,rating,comments,created_at) VALUES(?,?,?,?)",
            (booking["id"], rating, comments, datetime.now(timezone.utc).isoformat()),
        )
        connection.execute(
            "UPDATE guest_bookings SET status='Feedback Received' WHERE id=?", (booking["id"],)
        )
    return jsonify(ok=True, status="Feedback Received")


@app.get("/feedback/<token>")
def feedback_page(token):
    return render_template("index.html")


@app.post("/api/engineer/repair-requests")
def submit_repair():
    data = request.get_json(silent=True) or {}
    code = (data.get("pipeline_code") or "").strip()
    note = (data.get("repair_note") or "").strip()
    if not code or not note:
        return jsonify(error="Pipeline ID and repair note are required."), 400

    with db() as connection:
        pipeline = connection.execute(
            "SELECT * FROM pipelines WHERE pipeline_code=?", (code,)
        ).fetchone()
        if not pipeline:
            return jsonify(error="Pipeline not found."), 404
        if pipeline["official_status"] == "Normal":
            return jsonify(error="This pipeline is already officially Normal."), 409

        request_code = "VR-" + uuid.uuid4().hex[:8].upper()
        now = datetime.now(timezone.utc).isoformat()
        pressure = float(data.get("updated_pressure", max(40, pipeline["pressure"] + 14)))
        flow = float(data.get("updated_flow", max(170, pipeline["flow"] - 90)))
        connection.execute(
            """INSERT INTO repair_requests
               (request_code,pipeline_id,engineer_name,engineer_id,previous_status,
                previous_pressure,previous_flow,updated_pressure,updated_flow,repair_note,submitted_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                request_code,
                pipeline["id"],
                data.get("engineer_name", "Demo Engineer"),
                data.get("engineer_id", "DEMO-ENG-001"),
                pipeline["official_status"],
                pipeline["pressure"],
                pipeline["flow"],
                pressure,
                flow,
                note,
                now,
            ),
        )
        for supervisor in connection.execute("SELECT id FROM supervisors WHERE active=1").fetchall():
            connection.execute(
                "INSERT INTO notifications(recipient_role,recipient_id,message,created_at) VALUES(?,?,?,?)",
                ("supervisor", supervisor["id"], f"New repair verification {request_code} for {code}", now),
            )
    return jsonify(ok=True, request_code=request_code, status="Pending Supervisor Approval"), 201


@app.post("/api/supervisor/login")
def login():
    data = request.get_json(silent=True) or {}
    identity = (data.get("identity") or "").strip()
    password = data.get("password", "")
    access_code = data.get("access_code", "")
    with db() as connection:
        users = connection.execute(
            """SELECT * FROM supervisors WHERE active=1 AND
               (lower(username)=lower(?) OR lower(email)=lower(?) OR lower(full_name)=lower(?))""",
            (identity, identity, identity),
        ).fetchall()
    user = next(
        (
            candidate
            for candidate in users
            if check_password_hash(candidate["password_hash"], password)
            and check_password_hash(candidate["code_hash"], access_code)
        ),
        None,
    )
    if not user:
        return jsonify(error="Incorrect supervisor name, username/email, password or personal access code."), 401
    session.clear()
    session.update(role="supervisor", supervisor_id=user["id"], supervisor_name=user["full_name"])
    return jsonify(ok=True, name=user["full_name"])


@app.post("/api/supervisor/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/supervisor/summary")
@supervisor_required
def summary():
    with db() as connection:
        pipeline_rows = connection.execute(
            "SELECT official_status,COUNT(*) AS count FROM pipelines GROUP BY official_status"
        ).fetchall()
        request_rows = connection.execute(
            "SELECT status,COUNT(*) AS count FROM repair_requests GROUP BY status"
        ).fetchall()
    pipeline_counts = {row["official_status"]: row["count"] for row in pipeline_rows}
    request_counts = {row["status"]: row["count"] for row in request_rows}
    return jsonify(
        total=sum(pipeline_counts.values()),
        normal_count=pipeline_counts.get("Normal", 0),
        potential_count=pipeline_counts.get("Potential Leak", 0),
        leak_count=pipeline_counts.get("Leakage Suspected", 0),
        pending_count=request_counts.get("Pending Supervisor Approval", 0),
        approved_count=request_counts.get("Approved", 0),
        rejected_count=request_counts.get("Rejected", 0),
    )


@app.get("/api/supervisor/requests")
@supervisor_required
def requests_list():
    with db() as connection:
        rows = connection.execute(
            """SELECT r.*,p.pipeline_code,p.area,p.location,p.lat AS latitude,p.lon AS longitude
               FROM repair_requests r JOIN pipelines p ON p.id=r.pipeline_id ORDER BY r.id DESC"""
        ).fetchall()
    return jsonify(requests=[dict(row) for row in rows])


@app.post("/api/supervisor/requests/<int:request_id>/decision")
@supervisor_required
def decision(request_id):
    data = request.get_json(silent=True) or {}
    choice = data.get("decision")
    comments = (data.get("comments") or "").strip()
    if choice not in ("approve", "reject") or (choice == "reject" and not comments):
        return jsonify(error="Choose approve/reject; rejection requires a reason."), 400

    with db() as connection:
        repair = connection.execute(
            """SELECT r.*,p.pipeline_code FROM repair_requests r
               JOIN pipelines p ON p.id=r.pipeline_id WHERE r.id=?""",
            (request_id,),
        ).fetchone()
        if not repair:
            return jsonify(error="Request not found."), 404
        if repair["status"] != "Pending Supervisor Approval":
            return jsonify(error="Request already reviewed."), 409

        status = "Approved" if choice == "approve" else "Rejected"
        now = datetime.now(timezone.utc).isoformat()
        connection.execute(
            """UPDATE repair_requests SET status=?,rejection_reason=?,reviewed_at=?,reviewed_by=?
               WHERE id=?""",
            (status, None if choice == "approve" else comments, now, session["supervisor_id"], request_id),
        )
        if choice == "approve":
            connection.execute(
                """UPDATE pipelines SET official_status='Normal',pressure=?,flow=?,updated_at=?
                   WHERE id=?""",
                (repair["updated_pressure"], repair["updated_flow"], now, repair["pipeline_id"]),
            )
        connection.execute(
            """INSERT INTO verification_history(request_id,supervisor_id,decision,comments,created_at)
               VALUES(?,?,?,?,?)""",
            (request_id, session["supervisor_id"], status, comments, now),
        )
        connection.execute(
            "INSERT INTO notifications(recipient_role,recipient_id,message,created_at) VALUES(?,?,?,?)",
            ("engineer", None, f"{repair['pipeline_code']}: {status}. {comments}", now),
        )
    return jsonify(ok=True, status=status)


@app.cli.command("create-supervisor")
@click.option("--username", prompt=True)
@click.option("--email", prompt=True)
@click.option("--name", prompt="Full name")
@click.password_option("--password", confirmation_prompt=True)
@click.password_option("--access-code", confirmation_prompt=True)
def create_supervisor(username, email, name, password, access_code):
    with db() as connection:
        try:
            connection.execute(
                """INSERT INTO supervisors(username,email,full_name,password_hash,code_hash)
                   VALUES(?,?,?,?,?)""",
                (
                    username,
                    email,
                    name,
                    generate_password_hash(password),
                    generate_password_hash(access_code),
                ),
            )
            click.echo("Supervisor account created.")
        except sqlite3.IntegrityError:
            click.echo("Username or email already exists.")


@app.cli.command("seed-supervisor-demo")
@click.option(
    "--password",
    envvar="LEAKALERT_DEMO_SUPERVISOR_PASSWORD",
    help="Password for demo accounts; generated randomly when omitted.",
)
@click.option(
    "--access-code",
    envvar="LEAKALERT_DEMO_SUPERVISOR_ACCESS_CODE",
    help="Access code for demo accounts; generated randomly when omitted.",
)
def seed_supervisor_demo(password, access_code):
    now = datetime.now(timezone.utc).isoformat()
    credentials = []
    demo_accounts = (
        ("asha.rao", "asha.rao@leakalert.local", "Asha Rao"),
        ("rohan.mehta", "rohan.mehta@leakalert.local", "Rohan Mehta"),
    )
    with db() as connection:
        for index, (username, email, name) in enumerate(demo_accounts, 1):
            user = connection.execute(
                "SELECT id FROM supervisors WHERE username=? OR email=?", (username, email)
            ).fetchone()
            legacy = None
            if not user:
                legacy = connection.execute(
                    "SELECT id FROM supervisors WHERE username=?", (f"demo.supervisor.{index}",)
                ).fetchone()
            if user or legacy:
                account_id = (user or legacy)["id"]
                updates = ["username=?", "email=?", "full_name=?"]
                values = [username, email, name]
                if password:
                    updates.append("password_hash=?")
                    values.append(generate_password_hash(password))
                if access_code:
                    updates.append("code_hash=?")
                    values.append(generate_password_hash(access_code))
                values.append(account_id)
                connection.execute(
                    "UPDATE supervisors SET " + ",".join(updates) + " WHERE id=?", values
                )
                if password or access_code:
                    click.echo(f"Updated supplied demo credentials for {username}.")
                continue

            account_password = password or secrets.token_urlsafe(16)
            account_code = access_code or secrets.token_urlsafe(12)
            connection.execute(
                """INSERT INTO supervisors(username,email,full_name,password_hash,code_hash)
                   VALUES(?,?,?,?,?)""",
                (
                    username,
                    email,
                    name,
                    generate_password_hash(account_password),
                    generate_password_hash(account_code),
                ),
            )
            credentials.append((username, email, account_password, account_code))

        candidates = connection.execute(
            """SELECT p.* FROM pipelines p
               WHERE p.official_status IN ('Potential Leak','Leakage Suspected')
               AND NOT EXISTS (
                 SELECT 1 FROM repair_requests r
                 WHERE r.pipeline_id=p.id AND r.engineer_id='DEMO-VERIFY-SEED'
               )
               ORDER BY p.area,p.pipeline_code LIMIT 3"""
        ).fetchall()
        supervisors = connection.execute("SELECT id FROM supervisors WHERE active=1").fetchall()
        seeded = 0
        for pipeline in candidates:
            request_code = "VR-DEMO-" + uuid.uuid4().hex[:8].upper()
            note = "Demo supervisor verification sample. Confirm the simulated readings before making a decision."
            connection.execute(
                """INSERT INTO repair_requests
                   (request_code,pipeline_id,engineer_name,engineer_id,previous_status,
                    previous_pressure,previous_flow,updated_pressure,updated_flow,repair_note,submitted_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    request_code,
                    pipeline["id"],
                    "Demo Engineer",
                    "DEMO-VERIFY-SEED",
                    pipeline["official_status"],
                    pipeline["pressure"],
                    pipeline["flow"],
                    max(40, float(pipeline["pressure"]) + 14),
                    max(170, float(pipeline["flow"]) - 90),
                    note,
                    now,
                ),
            )
            for supervisor in supervisors:
                connection.execute(
                    "INSERT INTO notifications(recipient_role,recipient_id,message,created_at) VALUES(?,?,?,?)",
                    (
                        "supervisor",
                        supervisor["id"],
                        f"New demo verification {request_code} for {pipeline['pipeline_code']}",
                        now,
                    ),
                )
            seeded += 1

    if credentials:
        click.echo("New demo supervisor credentials (shown only once):")
        for username, email, account_password, account_code in credentials:
            click.echo(
                f"Username: {username}\nEmail: {email}\nPassword: {account_password}\nAccess code: {account_code}"
            )
    elif password or access_code:
        click.echo("Supplied password/access code set for existing demo supervisors.")
    else:
        click.echo("Existing demo supervisor credentials were not changed.")
    click.echo(f"Created {seeded} pending demo pipeline verification request(s).")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)

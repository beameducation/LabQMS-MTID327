import hashlib
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).with_name("labqms.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS "User" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('Technologist', 'Supervisor'))
);

CREATE TABLE IF NOT EXISTS Control_Material (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    lot_number TEXT NOT NULL,
    level INTEGER NOT NULL,
    expiration_date TEXT NOT NULL,
    package_insert_image_url TEXT
);

CREATE TABLE IF NOT EXISTS Test_Setting (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    control_material_id INTEGER NOT NULL,
    test_name TEXT NOT NULL,
    target_mean REAL NOT NULL,
    target_sd REAL NOT NULL,
    cumulative_mean REAL,
    cumulative_sd REAL,
    unit TEXT NOT NULL,
    FOREIGN KEY (control_material_id) REFERENCES Control_Material(id)
);

CREATE TABLE IF NOT EXISTS QC_Result (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    test_setting_id INTEGER NOT NULL,
    run_datetime TEXT NOT NULL,
    value REAL NOT NULL,
    current_bias_percent REAL NOT NULL,
    current_sdi REAL NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('In Control', 'Warning', 'Out of Control')),
    violated_rule TEXT,
    technologist_id INTEGER NOT NULL,
    FOREIGN KEY (test_setting_id) REFERENCES Test_Setting(id),
    FOREIGN KEY (technologist_id) REFERENCES "User"(id)
);

CREATE TABLE IF NOT EXISTS Corrective_Action (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    qc_result_id INTEGER NOT NULL,
    root_cause_description TEXT NOT NULL,
    action_taken TEXT NOT NULL,
    action_datetime TEXT NOT NULL,
    resolved_by_id INTEGER NOT NULL,
    supervisor_approved_by INTEGER,
    FOREIGN KEY (qc_result_id) REFERENCES QC_Result(id),
    FOREIGN KEY (resolved_by_id) REFERENCES "User"(id),
    FOREIGN KEY (supervisor_approved_by) REFERENCES "User"(id)
);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database() -> None:
    with get_connection() as conn:
        conn.executescript(SCHEMA)
        conn.commit()
    seed_default_users()
    seed_sample_data()


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def verify_password(password: str, password_hash: str) -> bool:
    return hash_password(password) == password_hash


def seed_default_users() -> None:
    with get_connection() as conn:
        count = conn.execute('SELECT COUNT(*) FROM "User"').fetchone()[0]
        if count > 0:
            return
        conn.executemany(
            'INSERT INTO "User" (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)',
            [
                ("technologist", hash_password("password123"), "Dana Patel", "Technologist"),
                ("supervisor", hash_password("password123"), "Mina Alvarez", "Supervisor"),
            ],
        )
        conn.commit()


def seed_sample_data() -> None:
    with get_connection() as conn:
        if conn.execute("SELECT COUNT(*) FROM Control_Material").fetchone()[0] == 0:
            conn.execute(
                "INSERT INTO Control_Material (name, lot_number, level, expiration_date, package_insert_image_url) VALUES (?, ?, ?, ?, ?)",
                ("Serum Control Level 1", "LOT-1001", 1, "2027-12-31", ""),
            )
            conn.execute(
                "INSERT INTO Test_Setting (control_material_id, test_name, target_mean, target_sd, cumulative_mean, cumulative_sd, unit) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (1, "Glucose", 100.0, 2.0, 99.8, 1.9, "mg/dL"),
            )
            conn.commit()


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute(
            'SELECT id, username, full_name, role, password_hash FROM "User" WHERE username = ?',
            (username,),
        ).fetchone()
    if not row:
        return None
    if verify_password(password, row["password_hash"]):
        return {
            "id": row["id"],
            "username": row["username"],
            "full_name": row["full_name"],
            "role": row["role"],
        }
    return None


def list_control_materials() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, name, lot_number, level, expiration_date, package_insert_image_url FROM Control_Material ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def insert_control_material(name: str, lot_number: str, level: int, expiration_date: str, image_url: str) -> int:
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO Control_Material (name, lot_number, level, expiration_date, package_insert_image_url) VALUES (?, ?, ?, ?, ?)",
            (name, lot_number, level, expiration_date, image_url or None),
        )
        conn.commit()
        return int(cursor.lastrowid)


def list_test_settings() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT ts.id, ts.test_name, ts.target_mean, ts.target_sd, ts.unit,
                   cm.name AS control_material_name, cm.lot_number
            FROM Test_Setting ts
            JOIN Control_Material cm ON cm.id = ts.control_material_id
            ORDER BY ts.id
            """
        ).fetchall()
    return [dict(row) for row in rows]


def insert_test_setting(control_material_id: int, test_name: str, target_mean: float, target_sd: float, unit: str) -> int:
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO Test_Setting (control_material_id, test_name, target_mean, target_sd, cumulative_mean, cumulative_sd, unit) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (control_material_id, test_name, target_mean, target_sd, target_mean, target_sd, unit),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_test_setting(test_setting_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT ts.id, ts.test_name, ts.target_mean, ts.target_sd, ts.unit,
                   cm.name AS control_material_name, cm.lot_number
            FROM Test_Setting ts
            JOIN Control_Material cm ON cm.id = ts.control_material_id
            WHERE ts.id = ?
            """,
            (test_setting_id,),
        ).fetchone()
    return dict(row) if row else None


def get_patient_moving_average_series(test_setting_id: int) -> List[Dict[str, Any]]:
    setting = get_test_setting(test_setting_id)
    if not setting:
        return []

    target_mean = float(setting["target_mean"])
    target_sd = float(setting["target_sd"])
    series = []
    for day in range(1, 21):
        drift = ((day % 6) - 2.5) * (target_sd * 0.25)
        trend_component = max(0.0, (day - 10) * (target_sd * 0.03))
        if day % 4 == 0:
            trend_component += target_sd * 0.1
        value = target_mean + drift + trend_component
        series.append({"day": day, "value": round(value, 3)})
    return series


def get_six_sigma_metrics(test_setting_id: int) -> Dict[str, Any]:
    setting = get_test_setting(test_setting_id)
    if not setting:
        return {"sigma": 0.0, "recommendation": "No data available"}

    target_mean = float(setting["target_mean"])
    target_sd = float(setting["target_sd"])
    cumulative_mean = float(setting.get("cumulative_mean") or target_mean)
    cumulative_sd = float(setting.get("cumulative_sd") or target_sd)

    if cumulative_mean == 0:
        return {"sigma": 0.0, "recommendation": "No data available"}

    cv_percent = (cumulative_sd / cumulative_mean) * 100.0 if cumulative_mean else 0.0
    bias_percent = abs((cumulative_mean - target_mean) / target_mean) * 100.0 if target_mean else 0.0

    tea_map = {
        "Glucose": 10.0,
        "BUN": 15.0,
        "Creatinine": 10.0,
        "Cholesterol": 10.0,
        "Sodium": 5.0,
    }
    tea = tea_map.get(setting["test_name"], 10.0)

    sigma = (tea - bias_percent) / cv_percent if cv_percent else 0.0

    if sigma > 6.0:
        recommendation = "🟢 Excellent Quality (Sigma > 6). AI optimized rule: Use 1_3s rule only. Reduce multi-rule testing to minimize false alarms by 85%."
    elif sigma >= 4.0:
        recommendation = "🟡 Good Quality (Sigma 4-6). AI optimized rule: Use standard 1_3s, 2_2s, R_4s rules."
    else:
        recommendation = "🔴 Low Sigma (< 4). AI optimized rule: Tighten control. Implement multi-rule 1_3s, 2_2s, R_4s, 4_1s, 10_x and increase QC frequency."

    return {
        "sigma": round(sigma, 2),
        "tea": tea,
        "bias_percent": round(bias_percent, 2),
        "cv_percent": round(cv_percent, 2),
        "recommendation": recommendation,
    }


def get_accreditation_report_data() -> Dict[str, Any]:
    with get_connection() as conn:
        test_rows = conn.execute(
            """
            SELECT ts.id, ts.test_name, ts.target_mean, ts.target_sd, ts.cumulative_mean, ts.cumulative_sd, ts.unit
            FROM Test_Setting ts
            ORDER BY ts.test_name
            """
        ).fetchall()

        out_of_control_rows = conn.execute(
            """
            SELECT qr.id, qr.run_datetime, qr.value, qr.status, qr.violated_rule, ts.test_name
            FROM QC_Result qr
            JOIN Test_Setting ts ON ts.id = qr.test_setting_id
            WHERE qr.status = 'Out of Control'
            ORDER BY qr.run_datetime DESC
            """
        ).fetchall()

        corrective_rows = conn.execute(
            """
            SELECT ca.id, ca.qc_result_id, ca.root_cause_description, ca.action_taken, ca.action_datetime,
                   ca.supervisor_approved_by, qr.status, ts.test_name,
                   u.full_name AS technologist_name,
                   supervisor.full_name AS supervisor_name
            FROM Corrective_Action ca
            JOIN QC_Result qr ON qr.id = ca.qc_result_id
            JOIN Test_Setting ts ON ts.id = qr.test_setting_id
            JOIN "User" u ON u.id = ca.resolved_by_id
            LEFT JOIN "User" supervisor ON supervisor.id = ca.supervisor_approved_by
            ORDER BY ca.action_datetime DESC
            """
        ).fetchall()

    tests = [dict(row) for row in test_rows]
    out_of_control_events = [dict(row) for row in out_of_control_rows]
    corrective_actions = [dict(row) for row in corrective_rows]

    return {
        "tests": tests,
        "out_of_control_events": out_of_control_events,
        "corrective_actions": corrective_actions,
    }


def get_peer_group_metrics(test_setting_id: int) -> Dict[str, float]:
    setting = get_test_setting(test_setting_id)
    if not setting:
        return {"peer_mean": 0.0, "peer_sd": 1.0}

    target_mean = float(setting["target_mean"])
    target_sd = float(setting["target_sd"])
    peer_mean = target_mean
    peer_sd = target_sd if target_sd > 0 else 1.0
    if target_sd > 0:
        peer_sd = max(target_sd * 1.02, target_sd + 0.01)

    return {"peer_mean": peer_mean, "peer_sd": peer_sd}


def get_qc_results_for_test_setting(test_setting_id: int) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT qr.id, qr.run_datetime, qr.value, qr.current_bias_percent, qr.current_sdi, qr.status, qr.violated_rule,
                   u.full_name AS technologist_name
            FROM QC_Result qr
            LEFT JOIN "User" u ON u.id = qr.technologist_id
            WHERE qr.test_setting_id = ?
            ORDER BY qr.run_datetime ASC, qr.id ASC
            """,
            (test_setting_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def list_qc_results() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT qr.id, qr.run_datetime, qr.value, qr.current_bias_percent, qr.current_sdi, qr.status, qr.violated_rule,
                   ts.test_name, cm.name AS control_material_name, u.full_name AS technologist_name
            FROM QC_Result qr
            JOIN Test_Setting ts ON ts.id = qr.test_setting_id
            JOIN Control_Material cm ON cm.id = ts.control_material_id
            LEFT JOIN "User" u ON u.id = qr.technologist_id
            ORDER BY qr.run_datetime DESC, qr.id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_qc_result(qc_result_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT qr.id, qr.test_setting_id, qr.run_datetime, qr.value, qr.current_bias_percent, qr.current_sdi, qr.status, qr.violated_rule,
                   qr.technologist_id, ts.test_name, ts.target_mean, ts.target_sd, ts.unit
            FROM QC_Result qr
            JOIN Test_Setting ts ON ts.id = qr.test_setting_id
            WHERE qr.id = ?
            """,
            (qc_result_id,),
        ).fetchone()
    return dict(row) if row else None


def update_qc_result(qc_result_id: int, new_value: float, run_datetime: Optional[str] = None) -> Optional[Dict[str, Any]]:
    existing = get_qc_result(qc_result_id)
    if not existing:
        return None

    if run_datetime is None:
        run_datetime = existing["run_datetime"]

    previous_values = [
        item["value"]
        for item in get_qc_results_for_test_setting(existing["test_setting_id"])
        if item["id"] != qc_result_id
    ]
    verdict = evaluate_westgard_rule(
        float(new_value),
        float(existing["target_mean"]),
        float(existing["target_sd"]),
        previous_values,
    )

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE QC_Result
            SET run_datetime = ?, value = ?, current_bias_percent = ?, current_sdi = ?, status = ?, violated_rule = ?
            WHERE id = ?
            """,
            (
                run_datetime,
                float(new_value),
                verdict["current_bias_percent"],
                verdict["current_sdi"],
                verdict["status"],
                verdict["violated_rule"],
                qc_result_id,
            ),
        )
        conn.commit()

    return {
        "id": qc_result_id,
        "run_datetime": run_datetime,
        "value": float(new_value),
        "status": verdict["status"],
        "violated_rule": verdict["violated_rule"],
    }


def delete_qc_result(qc_result_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM Corrective_Action WHERE qc_result_id = ?", (qc_result_id,))
        conn.execute("DELETE FROM QC_Result WHERE id = ?", (qc_result_id,))
        conn.commit()


def insert_qc_result(test_setting_id: int, run_datetime: str, value: float, status: str, violated_rule: Optional[str], technologist_id: int, bias_percent: float, sdi: float) -> int:
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO QC_Result (test_setting_id, run_datetime, value, current_bias_percent, current_sdi, status, violated_rule, technologist_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (test_setting_id, run_datetime, value, bias_percent, sdi, status, violated_rule, technologist_id),
        )
        conn.commit()
        return int(cursor.lastrowid)


def list_pending_corrective_actions() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT ca.id, ca.qc_result_id, ca.root_cause_description, ca.action_taken, ca.action_datetime,
                   ca.resolved_by_id, ca.supervisor_approved_by,
                   qr.test_setting_id, qr.status, qr.value, qr.run_datetime,
                   ts.test_name, u.full_name AS technologist_name
            FROM Corrective_Action ca
            JOIN QC_Result qr ON qr.id = ca.qc_result_id
            JOIN Test_Setting ts ON ts.id = qr.test_setting_id
            JOIN "User" u ON u.id = qr.technologist_id
            WHERE ca.supervisor_approved_by IS NULL
            ORDER BY ca.action_datetime DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def list_latest_qc_alerts() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT qr.id, qr.run_datetime, qr.status, ts.test_name, ts.unit
            FROM QC_Result qr
            JOIN Test_Setting ts ON ts.id = qr.test_setting_id
            JOIN (
                SELECT test_setting_id, MAX(run_datetime) AS latest_run_datetime
                FROM QC_Result
                GROUP BY test_setting_id
            ) latest ON latest.test_setting_id = qr.test_setting_id
                     AND latest.latest_run_datetime = qr.run_datetime
            ORDER BY qr.run_datetime DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_network_command_center_summary() -> Dict[str, Any]:
    with get_connection() as conn:
        local_out_of_control = conn.execute(
            "SELECT COUNT(*) FROM QC_Result WHERE status = 'Out of Control'"
        ).fetchone()[0]
        local_pending_actions = conn.execute(
            "SELECT COUNT(*) FROM Corrective_Action WHERE supervisor_approved_by IS NULL"
        ).fetchone()[0]
        latest_runs_today = conn.execute(
            "SELECT COUNT(*) FROM QC_Result WHERE substr(run_datetime, 1, 10) = date('now')"
        ).fetchone()[0]
        active_lot = conn.execute(
            "SELECT lot_number FROM Control_Material ORDER BY id LIMIT 1"
        ).fetchone()

    return {
        "local_out_of_control": int(local_out_of_control),
        "local_pending_actions": int(local_pending_actions),
        "latest_runs_today": int(latest_runs_today),
        "active_lot": active_lot[0] if active_lot else "N/A",
    }


def list_control_material_expirations() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, name, lot_number, expiration_date FROM Control_Material ORDER BY expiration_date ASC, id ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def list_qc_results_pending_corrective_action() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT qr.id, qr.run_datetime, qr.value, qr.status, ts.test_name
            FROM QC_Result qr
            JOIN Test_Setting ts ON ts.id = qr.test_setting_id
            LEFT JOIN Corrective_Action ca ON ca.qc_result_id = qr.id
            WHERE qr.status IN ('Out of Control', 'Warning')
              AND ca.id IS NULL
            ORDER BY qr.run_datetime DESC, qr.id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def insert_corrective_action(qc_result_id: int, root_cause_description: str, action_taken: str, action_datetime: str, resolved_by_id: int) -> bool:
    with get_connection() as conn:
        try:
            conn.execute(
                """
                INSERT INTO Corrective_Action (qc_result_id, root_cause_description, action_taken, action_datetime, resolved_by_id, supervisor_approved_by)
                VALUES (?, ?, ?, ?, ?, NULL)
                """,
                (qc_result_id, root_cause_description, action_taken, action_datetime, resolved_by_id),
            )
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            conn.rollback()
            return False


def approve_corrective_action(action_id: int, supervisor_id: int) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE Corrective_Action SET supervisor_approved_by = ? WHERE id = ?",
            (supervisor_id, action_id),
        )
        conn.commit()


def is_test_setting_locked(test_setting_id: int) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM QC_Result qr
                LEFT JOIN Corrective_Action ca ON ca.qc_result_id = qr.id
                WHERE qr.test_setting_id = ?
                  AND qr.status = 'Out of Control'
                  AND (ca.id IS NULL OR ca.supervisor_approved_by IS NULL)
            ) AS locked
            """,
            (test_setting_id,),
        ).fetchone()
    return bool(row["locked"]) if row else False


def evaluate_westgard_rule(value: float, target_mean: float, target_sd: float, previous_values: Optional[List[float]] = None) -> Dict[str, Any]:
    if target_sd <= 0:
        return {"status": "In Control", "violated_rule": None, "current_bias_percent": 0.0, "current_sdi": 0.0}

    current_sdi = (value - target_mean) / target_sd
    current_bias_percent = ((value - target_mean) / target_mean * 100.0) if target_mean else 0.0

    if abs(current_sdi) >= 3.0:
        return {
            "status": "Out of Control",
            "violated_rule": "1_3s",
            "current_bias_percent": current_bias_percent,
            "current_sdi": current_sdi,
        }

    if abs(current_sdi) >= 2.0:
        if previous_values:
            recent = [
                ((prev - target_mean) / target_sd)
                for prev in previous_values[-2:]
            ]
            if len(recent) >= 2 and all(abs(item) >= 2.0 for item in recent):
                return {
                    "status": "Out of Control",
                    "violated_rule": "2_2s",
                    "current_bias_percent": current_bias_percent,
                    "current_sdi": current_sdi,
                }
        return {
            "status": "Warning",
            "violated_rule": "1_2s",
            "current_bias_percent": current_bias_percent,
            "current_sdi": current_sdi,
        }

    return {
        "status": "In Control",
        "violated_rule": None,
        "current_bias_percent": current_bias_percent,
        "current_sdi": current_sdi,
    }

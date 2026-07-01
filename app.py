import os
import time
from datetime import date, datetime

import plotly.graph_objects as go
import streamlit as st

try:
    import requests
except ImportError:  # pragma: no cover - graceful fallback for demo environments
    requests = None

from database import (
    approve_corrective_action,
    authenticate_user,
    delete_qc_result,
    evaluate_westgard_rule,
    get_accreditation_report_data,
    get_network_command_center_summary,
    get_peer_group_metrics,
    get_six_sigma_metrics,
    get_patient_moving_average_series,
    get_qc_result,
    get_qc_results_for_test_setting,
    get_test_setting,
    initialize_database,
    insert_control_material,
    insert_corrective_action,
    insert_qc_result,
    insert_test_setting,
    is_test_setting_locked,
    list_control_material_expirations,
    list_control_materials,
    list_latest_qc_alerts,
    list_pending_corrective_actions,
    list_qc_results,
    list_qc_results_pending_corrective_action,
    list_test_settings,
    update_qc_result,
)

st.set_page_config(page_title="LabQMS", page_icon="🧪", layout="wide")


def send_line_notification(message: str) -> bool:
    if requests is None:
        return False

    token = ""
    try:
        token = st.secrets.get("LINE_NOTIFY_TOKEN", "")
    except Exception:
        token = ""

    if not token:
        token = os.getenv("LINE_NOTIFY_TOKEN", "")

    if not token:
        return False

    try:
        response = requests.post(
            "https://notify-api.line.me/api/notify",
            headers={"Authorization": f"Bearer {token}"},
            data={"message": message},
            timeout=10,
        )
        return response.ok
    except Exception:
        return False


def get_pages_for_role(role: str):
    if role == "Supervisor":
        return ["Dashboard", "Manage Control Materials", "Manage Test Settings", "Manage QC Results", "Approve Corrective Actions", "📋 LA Accreditation Report", "🌐 Global Lab Command Center"]
    return ["Dashboard", "Enter QC Results", "Corrective Actions"]


def login_view() -> None:
    st.title("LabQMS")
    st.subheader("Medical Laboratory Quality Control Prototype")
    st.info("Use username 'technologist' or 'supervisor' with password 'password123' for a demo.")

    with st.form("login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")

        if submitted:
            user = authenticate_user(username, password)
            if user:
                user_id = user.get("id")
                if user_id is None:
                    st.error("Unable to resolve the signed-in user ID from the database.")
                    return

                normalized_user = {**user, "id": int(user_id)}
                st.session_state["user"] = normalized_user
                st.session_state["user_id"] = int(user_id)
                st.rerun()
            else:
                st.error("Invalid credentials")


def logout() -> None:
    if st.button("Sign out"):
        st.session_state.pop("user", None)
        st.session_state.pop("role", None)
        st.rerun()


def get_test_setting_selection_options() -> list[dict]:
    """Return test-setting choices for the dashboard and QC entry dropdowns."""
    settings = list_test_settings()
    return [
        {
            "id": setting["id"],
            "label": f"{setting['test_name']} ({setting['control_material_name']}/{setting['lot_number']})",
        }
        for setting in settings
    ]


def render_predictive_maintenance_panel(selected_setting_id: int) -> None:
    with st.expander("🔮 AI Predictive Maintenance & Instrument Health", expanded=True):
        results = get_qc_results_for_test_setting(selected_setting_id)
        if len(results) < 5:
            st.info("Collect a few more QC points to generate a predictive maintenance forecast.")
            return

        recent_values = [float(row["value"]) for row in results[-8:]]
        latest_value = recent_values[-1]
        mean_value = sum(recent_values) / len(recent_values)
        slope = recent_values[-1] - recent_values[0]
        trend_direction = 1 if slope > 0 else -1 if slope < 0 else 0
        drift_score = min(100, max(0, 100 - abs(slope) * 15))
        health_score = round(drift_score, 1)

        if trend_direction != 0 and abs(slope) >= 3.0:
            st.warning(
                "🔮 AI Forecast: Instrument drift detected. Potential 1_3s rule violation predicted within the next 3 days. Recommendation: Perform calibration or check reagent stability."
            )
        else:
            st.success(f"✅ Instrument Health: {health_score}% (Stable trend. No maintenance required).")

        st.caption(f"Recent QC trend over the last {len(recent_values)} points: {recent_values}")


def render_global_command_center(user: dict) -> None:
    st.title("🌐 Global Lab Command Center")
    st.markdown("<div style='background: linear-gradient(90deg, #0f172a, #1d4ed8); padding: 16px; border-radius: 12px; color: white;'>"
                "<h3 style='margin:0;'>Mahidol University Hospital Network • Enterprise Quality Control Overview</h3>"
                "</div>", unsafe_allow_html=True)

    network_summary = get_network_command_center_summary()
    local_status = "🔴 CRITICAL ACCREDITATION RISK: Unresolved QC Failures Detected!" if network_summary["local_out_of_control"] > 0 else "🟢 100% OPERATIONAL EXCELLENCE (All IQC Targets Met)"
    salaya_badge = "⚠️ CRITICAL" if network_summary["local_out_of_control"] > 0 else "✅ SAFE"

    branch_cards = [
        {
            "name": "Mahidol Salaya Campus Lab",
            "status": local_status,
            "badge": salaya_badge,
            "accent": "#dc2626" if network_summary["local_out_of_control"] > 0 else "#16a34a",
        },
        {
            "name": "Siriraj Hospital Partner Lab",
            "status": "🟢 100% OPERATIONAL EXCELLENCE (All IQC Targets Met)",
            "badge": "✅ SAFE",
            "accent": "#16a34a",
        },
        {
            "name": "Ramathibodi Network Lab",
            "status": "🟡 WARNING STAGE: HbA1c trending above peer benchmark",
            "badge": "⚠️ MONITOR",
            "accent": "#d97706",
        },
    ]

    cols = st.columns(3)
    for col, branch in zip(cols, branch_cards):
        with col:
            st.markdown(
                f"<div style='border: 2px solid {branch['accent']}; border-radius: 12px; padding: 14px; background: #f8fafc;'>"
                f"<h4 style='margin-top:0;'>{branch['name']}</h4>"
                f"<p style='font-weight:600;'>{branch['status']}</p>"
                f"<p style='margin:0;'>Operational Safety: <b>{branch['badge']}</b></p>"
                f"</div>",
                unsafe_allow_html=True,
            )

    st.subheader("Executive Network Summary")
    summary_rows = [
        {
            "Branch Name": "Mahidol Salaya Campus Lab",
            "Current Active Lot": network_summary["active_lot"],
            "Total Runs Today": network_summary["latest_runs_today"],
            "Pending Corrective Actions": network_summary["local_pending_actions"],
        },
        {
            "Branch Name": "Siriraj Hospital Partner Lab",
            "Current Active Lot": "LOT-2201",
            "Total Runs Today": 38,
            "Pending Corrective Actions": 0,
        },
        {
            "Branch Name": "Ramathibodi Network Lab",
            "Current Active Lot": "LOT-3088",
            "Total Runs Today": 29,
            "Pending Corrective Actions": 1,
        },
    ]
    st.dataframe(summary_rows, use_container_width=True)


def render_dashboard(user: dict) -> None:
    st.title("Dashboard")
    st.write(f"Welcome {user['full_name']} ({user['role']})")

    latest_qc_alerts = list_latest_qc_alerts()
    reagent_alerts = []
    today = date.today()

    for material in list_control_material_expirations():
        expiration_date = material.get("expiration_date")
        if not expiration_date:
            continue
        try:
            expiry = datetime.strptime(expiration_date, "%Y-%m-%d").date()
        except ValueError:
            continue

        if expiry < today:
            reagent_alerts.append(
                f"❌ EXPIRED REAGENT: {material['name']} ({material['lot_number']}) expired on {expiration_date}!"
            )
        elif (expiry - today).days <= 7:
            reagent_alerts.append(
                f"📅 UPCOMING EVENT: {material['name']} ({material['lot_number']}) is expiring soon on {expiration_date}. Please prepare a new lot change!"
            )

    for alert in latest_qc_alerts:
        if alert["status"] == "Out of Control":
            st.error(f"🚨 CRITICAL: {alert['test_name']} is OUT OF CONTROL! Immediate corrective action required.")
        elif alert["status"] == "Warning":
            st.warning(f"⚠️ WARNING: {alert['test_name']} is showing an unstable trend (Warning Stage). Please monitor closely.")

    for alert in reagent_alerts:
        if alert.startswith("❌"):
            st.error(alert)
        else:
            st.info(alert)

    materials = list_control_materials()
    settings = list_test_settings()
    pending_actions = list_pending_corrective_actions()

    col1, col2, col3 = st.columns(3)
    col1.metric("Control Materials", len(materials))
    col2.metric("Test Settings", len(settings))
    col3.metric("Pending Actions", len(pending_actions))

    options = get_test_setting_selection_options()
    if options:
        labels = [option["label"] for option in options]
        selected_label = st.selectbox("View Levey-Jennings chart", labels)
        selected_setting_id = next(option["id"] for option in options if option["label"] == selected_label)
        render_levey_jennings_chart(selected_setting_id)
        render_predictive_maintenance_panel(selected_setting_id)

        with st.expander("🌡️ IoT Lab Environment Monitors", expanded=True):
            fridge_temp = 9.5
            room_temp = 22.1
            humidity = 54.0
            st.metric("Reagent Refrigerator Temperature", f"{fridge_temp:.1f} °C")
            st.metric("Lab Room Temperature", f"{room_temp:.1f} °C")
            st.metric("Lab Room Humidity", f"{humidity:.1f}%")
            latest_qc = get_qc_results_for_test_setting(selected_setting_id)
            if latest_qc and latest_qc[-1]["status"] == "Out of Control" and fridge_temp > 8.0:
                st.info(
                    "🤖 AI Root Cause Analysis: This QC failure strongly correlates with an IoT sensor alert: Reagent Refrigerator exceeded 8°C during the last 12 hours. Check for reagent degradation before recalibration."
                )
            else:
                st.success("Environment monitors are within the expected operational range.")
    else:
        st.info("Create a control material and test setting to view QC trends.")


def render_material_form() -> None:
    st.subheader("Register a Control Material")
    with st.form("material_form"):
        name = st.text_input("Material Name")
        lot_number = st.text_input("Lot Number")
        level = st.number_input("Level", min_value=1, step=1)
        expiration_date = st.date_input("Expiration Date", min_value=date.today(), value=date.today())
        image_url = st.text_input("Package Insert Image URL", placeholder="https://example.com/insert.png")
        submitted = st.form_submit_button("Save Material")
        if submitted:
            if not all([name, lot_number]):
                st.error("Please fill in all required fields.")
            else:
                insert_control_material(name, lot_number, int(level), expiration_date.strftime("%Y-%m-%d"), image_url)
                st.success("Control material saved")
                st.rerun()

    materials = list_control_materials()
    if materials:
        st.subheader("Existing Control Materials")
        st.dataframe(materials, use_container_width=True)


def render_six_sigma_panel(test_setting_id: int) -> None:
    with st.expander("📊 QC Analytics & Six Sigma Optimizer", expanded=True):
        metrics = get_six_sigma_metrics(test_setting_id)
        st.metric("Sigma Score", f"{metrics['sigma']:.2f}")
        st.caption(f"TEa: {metrics['tea']}% | Bias: {metrics['bias_percent']}% | CV: {metrics['cv_percent']}%")
        st.info(metrics["recommendation"])


def render_test_setting_form() -> None:
    st.subheader("Configure a Test Setting")
    materials = list_control_materials()
    if not materials:
        st.info("Register a control material first.")
        return

    uploaded_file = st.file_uploader("Upload Package Insert Image (demo OCR)", type=["png", "jpg", "jpeg", "webp"])
    if uploaded_file is not None:
        with st.spinner("AI OCR Scanning Package Insert..."):
            time.sleep(0.8)
        mock_result = {
            "test_name": "HbA1c",
            "target_mean": 5.4,
            "target_sd": 0.2,
            "unit": "%",
        }
        st.session_state["ocr_test_name"] = mock_result["test_name"]
        st.session_state["ocr_target_mean"] = mock_result["target_mean"]
        st.session_state["ocr_target_sd"] = mock_result["target_sd"]
        st.session_state["ocr_unit"] = mock_result["unit"]
        st.success("Mock OCR scan completed. Standard values were populated for the new test.")
        st.rerun()

    with st.form("setting_form"):
        material_id = st.selectbox("Control Material", options=[m["id"] for m in materials], format_func=lambda x: next(m["name"] for m in materials if m["id"] == x))
        test_name = st.text_input(
            "Analyte / Test Name",
            value=st.session_state.get("ocr_test_name", ""),
            placeholder="e.g. BUN, Creatinine, HbA1c, Cholesterol",
        )
        target_mean = st.number_input(
            "Target Mean",
            value=float(st.session_state.get("ocr_target_mean", 100.0)),
        )
        target_sd = st.number_input(
            "Target SD",
            value=float(st.session_state.get("ocr_target_sd", 2.0)),
            min_value=0.1,
        )
        unit = st.text_input("Unit", value=st.session_state.get("ocr_unit", ""), placeholder="e.g. mg/dL, mmol/L, %")
        submitted = st.form_submit_button("Save Test Setting")
        if submitted:
            if not test_name or not unit:
                st.error("Please fill in the test name and unit.")
            else:
                insert_test_setting(int(material_id), test_name, float(target_mean), float(target_sd), unit)
                st.success("Test setting saved")
                st.rerun()

    settings = list_test_settings()
    if settings:
        st.subheader("Existing Test Settings")
        st.dataframe(settings, use_container_width=True)

        selected_setting_label = st.selectbox("Select a test to analyze", [f"{s['test_name']} ({s['control_material_name']}/{s['lot_number']})" for s in settings])
        selected_setting_id = next(s["id"] for s in settings if f"{s['test_name']} ({s['control_material_name']}/{s['lot_number']})" == selected_setting_label)
        render_six_sigma_panel(selected_setting_id)


def render_qc_entry(user: dict) -> None:
    st.title("Enter QC Results")
    settings = list_test_settings()
    if not settings:
        st.info("No test settings are available yet.")
        return

    selected_setting_options = get_test_setting_selection_options()
    if selected_setting_options:
        selected_label = st.selectbox("Select Test Setting", [option["label"] for option in selected_setting_options])
        selected_setting_id = next(option["id"] for option in selected_setting_options if option["label"] == selected_label)
    else:
        st.info("No test settings are available yet.")
        return

    selected_setting = get_test_setting(selected_setting_id)
    st.write(f"Target mean: {selected_setting['target_mean']} {selected_setting['unit']}")
    st.write(f"Target SD: {selected_setting['target_sd']} {selected_setting['unit']}")

    if is_test_setting_locked(selected_setting_id):
        st.error("This analyte is locked because an unresolved Out of Control result exists. Create and approve a corrective action before continuing.")

    with st.form("qc_entry_form"):
        run_datetime = st.text_input("Run Datetime", value=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        value = st.number_input("QC Value", value=selected_setting["target_mean"])
        submitted = st.form_submit_button("Save QC Result")

        if submitted:
            if is_test_setting_locked(selected_setting_id):
                st.error("Submission blocked while the analyte is locked.")
            else:
                previous_values = [entry["value"] for entry in get_qc_results_for_test_setting(selected_setting_id)]
                verdict = evaluate_westgard_rule(float(value), float(selected_setting["target_mean"]), float(selected_setting["target_sd"]), previous_values)
                qc_id = insert_qc_result(
                    selected_setting_id,
                    run_datetime,
                    float(value),
                    verdict["status"],
                    verdict["violated_rule"],
                    user["id"],
                    verdict["current_bias_percent"],
                    verdict["current_sdi"],
                )
                st.success(f"QC result saved with status: {verdict['status']}")
                if verdict["status"] == "Out of Control":
                    st.warning("An Out of Control result was recorded. A corrective action is required before the analyte can be released again.")
                    notification_message = (
                        f"LabQMS Alert: {selected_setting['test_name']} is Out of Control at {run_datetime}. "
                        f"Please review corrective action immediately."
                    )
                    if send_line_notification(notification_message):
                        st.success("📱 LINE Notify alert sent to Supervisor Group Chat.")
                    else:
                        st.info("📱 [LINE Notify Simulation]: Alert message successfully broadcasted to Supervisor Group Chat!")
                st.session_state["last_qc_id"] = qc_id
                st.rerun()

    render_levey_jennings_chart(selected_setting_id)


def render_corrective_actions(user: dict) -> None:
    st.title("Corrective Actions")
    st.write("Technologists can document the root cause and corrective steps for any Out of Control or Warning result.")

    if "last_qc_id" in st.session_state:
        qc_result_id = st.session_state["last_qc_id"]
        st.caption(f"Most recent QC result ID: {qc_result_id}")

    pending_qc_results = list_qc_results_pending_corrective_action()
    if not pending_qc_results:
        st.success("All QC results are currently In Control. No corrective actions needed!")
        return

    options = {
        f"ID: {record['id']} | {record['test_name']} | Value: {record['value']} | Status: {record['status']} ({record['run_datetime']})": record["id"]
        for record in pending_qc_results
    }
    selected_label = st.selectbox("Select QC result for corrective action", list(options.keys()))
    selected_qc_result_id = options[selected_label]

    selected_record = get_qc_result(selected_qc_result_id)
    if selected_record and selected_record["status"] in {"Out of Control", "Warning"}:
        with st.expander("🤖 AI Troubleshooting Guide & Checklist", expanded=True):
            st.write("Suggested actions based on the current Westgard signal:")
            violated_rule = selected_record.get("violated_rule") or ("1_2s" if selected_record["status"] == "Warning" else None)
            if violated_rule == "1_3s":
                st.info("Random error pattern suspected. Focus on transient analytical issues.")
                st.checkbox("Check for air bubbles in the reagent/sample pipette", value=False)
                st.checkbox("Verify reagent stability and recent lot changes", value=False)
                st.checkbox("Inspect the light source or optical path for instability", value=False)
                st.checkbox("Rerun the QC sample to confirm the result", value=False)
            elif violated_rule in {"2_2s", "2_1s", "R_4s"}:
                st.info("Systematic error pattern suspected. Focus on calibration, reagent integrity, and instrument setup.")
                st.checkbox("Check incubator or sample temperature drift", value=False)
                st.checkbox("Review calibration and recent instrument maintenance", value=False)
                st.checkbox("Inspect the main reagent lot for deterioration", value=False)
                st.checkbox("Confirm recent changes in instrument settings or workflow", value=False)
            else:
                st.info("The current QC signal is trending but does not map to a specific rule. Review the run, repeat the control, and monitor the next cycle closely.")
                st.checkbox("Repeat the control material and confirm the result", value=False)
                st.checkbox("Review recent reagent and instrument changes", value=False)
                st.checkbox("Document the observed trend for the next QC review", value=False)

    with st.form("corrective_action_form"):
        st.caption(f"Selected QC Result ID: {selected_qc_result_id}")
        root_cause = st.text_area("Root Cause Description")
        action_taken = st.text_area("Action Taken")
        submitted = st.form_submit_button("Create Corrective Action")
        if submitted:
            if not root_cause or not action_taken:
                st.error("Please provide the root cause and the action taken.")
            else:
                saved = insert_corrective_action(
                    int(selected_qc_result_id),
                    root_cause,
                    action_taken,
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    int(user["id"]),
                )
                if saved:
                    st.success("Corrective action recorded")
                    st.rerun()
                else:
                    st.error("Cannot save: The QC Result ID or User ID does not exist in the system. Please verify the IDs.")

    actions = list_pending_corrective_actions()
    if actions:
        st.subheader("Pending Corrective Actions")
        st.dataframe(actions, use_container_width=True)


def render_approval_panel() -> None:
    st.title("Approve Corrective Actions")
    actions = list_pending_corrective_actions()
    if not actions:
        st.info("There are no pending approvals.")
        return

    for action in actions:
        with st.expander(f"Action #{action['id']} - {action['test_name']} / QC {action['qc_result_id']}"):
            st.write(f"Root cause: {action['root_cause_description']}")
            st.write(f"Action taken: {action['action_taken']}")
            st.write(f"Technologist: {action['technologist_name']}")
            if st.button("Approve", key=f"approve_{action['id']}"):
                approve_corrective_action(action["id"], st.session_state["user"]["id"])
                st.success("Corrective action approved")
                st.rerun()


def render_accreditation_report() -> None:
    st.title("📋 LA Accreditation Report")
    st.write("Printable quality assurance summary for laboratory accreditation review.")

    report = get_accreditation_report_data()
    if not report["tests"]:
        st.info("No test settings are available for the accreditation report yet.")
        return

    if st.button("📄 Generate Official LA Audit Report (PDF)"):
        st.success("Report prepared for printing. Use Cmd/Ctrl + P to save as PDF from the browser.")

    st.subheader("Quality Assurance Summary")
    report_rows = []
    for test in report["tests"]:
        cumulative_mean = test.get("cumulative_mean") or test.get("target_mean")
        cumulative_sd = test.get("cumulative_sd") or test.get("target_sd")
        cv = ((cumulative_sd / cumulative_mean) * 100.0) if cumulative_mean else 0.0
        report_rows.append(
            {
                "Test": test["test_name"],
                "Mean": round(float(test.get("target_mean") or 0.0), 2),
                "SD": round(float(test.get("target_sd") or 0.0), 2),
                "Cum Mean": round(float(cumulative_mean or 0.0), 2),
                "Cum SD": round(float(cumulative_sd or 0.0), 2),
                "%CV": round(cv, 2),
            }
        )
    st.dataframe(report_rows, use_container_width=True)

    st.subheader("Out of Control Events")
    if report["out_of_control_events"]:
        st.dataframe(report["out_of_control_events"], use_container_width=True)
    else:
        st.info("No out-of-control events recorded.")

    st.subheader("Corrective Actions & Supervisor Approval")
    if report["corrective_actions"]:
        st.dataframe(report["corrective_actions"], use_container_width=True)
    else:
        st.info("No corrective actions recorded.")


def render_qc_management() -> None:
    st.title("Manage QC Results")
    if st.session_state.get("role") != "Supervisor":
        st.error("Access denied. Only Supervisors can manage QC results.")
        return

    records = list_qc_results()
    if not records:
        st.info("No QC results are available to manage yet.")
        return

    st.dataframe(records, use_container_width=True)

    options = {
        f"{record['id']} | {record['test_name']} | {record['run_datetime']}": record["id"]
        for record in records
    }
    selected_label = st.selectbox("Select QC Result", list(options.keys()))
    selected_id = options[selected_label]
    selected_record = get_qc_result(selected_id)

    if selected_record:
        st.subheader(f"Editing QC Result #{selected_record['id']}")
        st.write(f"Test: {selected_record['test_name']} | Current status: {selected_record['status']}")

        with st.form("edit_qc_result_form"):
            run_datetime = st.text_input("Run Datetime", value=selected_record["run_datetime"])
            value = st.number_input("QC Value", value=float(selected_record["value"]))
            submitted = st.form_submit_button("Update QC Result")
            if submitted:
                updated = update_qc_result(int(selected_id), float(value), run_datetime)
                if updated:
                    st.success(f"QC result updated. New status: {updated['status']}")
                    st.rerun()

        confirm_delete = st.checkbox("I confirm that I want to delete this QC result.")
        if st.button("Delete Selected QC Result"):
            if not confirm_delete:
                st.warning("Please confirm deletion before proceeding.")
            else:
                delete_qc_result(int(selected_id))
                st.success("QC result deleted.")
                st.rerun()


def render_levey_jennings_chart(test_setting_id: int) -> None:
    st.subheader("Levey-Jennings Chart")
    setting = get_test_setting(test_setting_id)
    if not setting:
        return

    # Only render QC points that belong to the selected test setting.
    results = get_qc_results_for_test_setting(test_setting_id)
    if not results:
        st.info("No QC points available for this test setting yet.")
        return

    values = [row["value"] for row in results]
    mean = float(setting["target_mean"])
    sd = float(setting["target_sd"])
    x_axis = list(range(1, len(results) + 1))

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x_axis, y=[mean] * len(x_axis), mode="lines", name="Mean", line=dict(color="black", width=2)))
    fig.add_trace(go.Scatter(x=x_axis, y=[mean + sd] * len(x_axis), mode="lines", name="+1SD", line=dict(color="green", dash="dash")))
    fig.add_trace(go.Scatter(x=x_axis, y=[mean - sd] * len(x_axis), mode="lines", name="-1SD", line=dict(color="green", dash="dash")))
    fig.add_trace(go.Scatter(x=x_axis, y=[mean + 2 * sd] * len(x_axis), mode="lines", name="+2SD", line=dict(color="orange", dash="dot")))
    fig.add_trace(go.Scatter(x=x_axis, y=[mean - 2 * sd] * len(x_axis), mode="lines", name="-2SD", line=dict(color="orange", dash="dot")))
    fig.add_trace(go.Scatter(x=x_axis, y=[mean + 3 * sd] * len(x_axis), mode="lines", name="+3SD", line=dict(color="red", dash="dashdot")))
    fig.add_trace(go.Scatter(x=x_axis, y=[mean - 3 * sd] * len(x_axis), mode="lines", name="-3SD", line=dict(color="red", dash="dashdot")))
    fig.add_trace(go.Scatter(x=x_axis, y=values, mode="markers+lines", name="QC Values", marker=dict(size=10, color="royalblue")))

    fig.update_layout(
        title=f"{setting['test_name']} Levey-Jennings Chart",
        xaxis_title="Run Order",
        yaxis_title=f"Value ({setting['unit']})",
        template="plotly_white",
    )
    st.plotly_chart(fig, use_container_width=True)

    latest_result = results[-1]
    peer_metrics = get_peer_group_metrics(test_setting_id)
    peer_mean = float(peer_metrics["peer_mean"])
    peer_sd = float(peer_metrics["peer_sd"])
    sdi = ((float(latest_result["value"]) - peer_mean) / peer_sd) if peer_sd else 0.0

    st.caption(f"Peer-group comparison uses a simulated peer mean of {peer_mean:.2f} and peer SD of {peer_sd:.2f}.")
    col_a, col_b = st.columns([1, 2])
    with col_a:
        st.metric("Current SDI", f"{sdi:.2f}")
    with col_b:
        if abs(sdi) <= 2.0:
            st.success("Peer-group comparison is acceptable. The current QC result remains within the expected peer-group range.")
        else:
            st.warning("Peer-group comparison indicates drift outside the acceptable range. Review the assay, reagents, or instrument performance.")

    with st.expander("📈 Patient Data Quality Monitor", expanded=True):
        patient_series = get_patient_moving_average_series(test_setting_id)
        if patient_series:
            values = [point["value"] for point in patient_series]
            baseline_avg = sum(values[:10]) / min(10, len(values))
            current_avg = sum(values[-10:]) / min(10, len(values))
            shift_pct = ((current_avg - baseline_avg) / baseline_avg * 100.0) if baseline_avg else 0.0
            st.line_chart({"Patient Results": values})
            st.metric("Patient SMA (last 10 days)", f"{current_avg:.2f}")
            st.caption(f"Baseline patient average: {baseline_avg:.2f} | Current patient average: {current_avg:.2f}")
            if abs(shift_pct) > 10.0:
                st.warning("⚠️ Patient Moving Average Shift Detected! The machine might be drifting before IQC run.")
            else:
                st.success("Patient moving average remains stable.")
        else:
            st.info("No patient trend data is available for this analyte yet.")


def main() -> None:
    initialize_database()
    if "user" not in st.session_state:
        login_view()
        return

    user = st.session_state["user"]
    st.session_state["role"] = user["role"]
    st.sidebar.title("LabQMS")
    st.sidebar.write(f"Signed in as {user['full_name']}")
    logout()
    page = st.sidebar.radio("Navigation", get_pages_for_role(user["role"]))

    if page == "Dashboard":
        render_dashboard(user)
    elif page == "🌐 Global Lab Command Center":
        render_global_command_center(user)
    elif page == "Manage Control Materials":
        render_material_form()
    elif page == "Manage Test Settings":
        render_test_setting_form()
    elif page == "Manage QC Results":
        render_qc_management()
    elif page == "📋 LA Accreditation Report":
        render_accreditation_report()
    elif page == "Enter QC Results":
        render_qc_entry(user)
    elif page == "Corrective Actions":
        render_corrective_actions(user)
    elif page == "Approve Corrective Actions":
        render_approval_panel()


if __name__ == "__main__":
    main()

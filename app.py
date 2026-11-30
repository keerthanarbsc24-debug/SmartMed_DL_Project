import streamlit as st
import database as db
import os
import json
import re
import calendar
from datetime import date, datetime
from io import BytesIO

from ocr import analyze_medicine_image

st.set_page_config(page_title="SmartMed", layout="wide", initial_sidebar_state="expanded")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
:root { --navy:#14263f; --teal:#168c88; --muted:#718096; --line:#e7edf3; }
html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
.stApp { background:#f4f7fb; color:var(--navy); }
[data-testid="stSidebar"] { background:linear-gradient(180deg,#13243d 0%,#1b3451 100%); border-right:1px solid #243b56; }
[data-testid="stSidebar"] * { color:#f4f8fc !important; }
[data-testid="stSidebar"] [data-testid="stRadio"] label { padding:7px 10px; border-radius:9px; }
[data-testid="stSidebar"] [data-testid="stRadio"] label:hover { background:#29435f; }
.main-title { font-family:'Manrope',sans-serif; font-size:34px; font-weight:800; color:#14263f; letter-spacing:-.7px; }
.main-subtitle { font-size:15px; color:#718096; margin:4px 0 25px; }
.section-title { font-family:'Manrope',sans-serif; font-size:21px; font-weight:750; color:#1a2c46; margin:14px 0; }
.stat-card { background:#fff; padding:22px 23px; border-radius:16px; border:1px solid #e7edf3; min-height:125px; box-shadow:0 5px 18px rgba(24,45,72,.035); }
.stat-label { font-size:13px; color:#718096; font-weight:650; }
.stat-value { font-size:31px; font-weight:800; color:#172c48; margin-top:8px; }
.stat-note { font-size:12px; color:#8794a7; margin-top:5px; }
.info-card { background:white; padding:18px; border:1px solid var(--line); border-radius:15px; margin-bottom:12px; box-shadow:0 4px 14px rgba(24,45,72,.03); }
.small-text { font-size:13px; color:#7a879b; }
[data-testid="stMetric"] { background:#fff; border:1px solid var(--line); border-radius:13px; padding:12px 15px; }
[data-testid="stVerticalBlockBorderWrapper"] { border-radius:15px !important; border-color:#e6edf4 !important; background:#fff; }
.stButton > button, [data-testid="stFormSubmitButton"] button { border-radius:10px; font-weight:650; min-height:42px; border:1px solid #dce5ee; transition:all .15s ease; }
.stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] button[kind="primary"] { background:#168c88; border-color:#168c88; color:white; }
.stButton > button:hover { border-color:#168c88; color:#168c88; }
.stButton > button[kind="primary"]:hover { background:#117a76; color:white; }
[data-testid="stAlert"] { border-radius:12px; }
[data-testid="stTabs"] button { font-weight:600; }
input, textarea { border-radius:9px !important; }
hr { border-color:#e6edf4; }
/* Quick Actions: make these buttons visibly clickable */
.st-key-quick_actions .stButton > button {
    background: #193451 !important;
    color: #ffffff !important;
    border: 1px solid #193451 !important;
    border-radius: 10px !important;
    min-height: 50px !important;
    font-weight: 700 !important;
    box-shadow: 0 3px 9px rgba(19, 36, 61, 0.10) !important;
    transition: all 0.18s ease-in-out !important;
}
.st-key-quick_actions .stButton > button p {
    color: #ffffff !important;
}
.st-key-quick_actions .stButton > button:hover {
    background: #244b70 !important;
    border-color: #244b70 !important;
    color: #ffffff !important;
    transform: translateY(-2px);
    box-shadow: 0 5px 14px rgba(19, 36, 61, 0.18) !important;
}
.st-key-quick_actions .stButton > button:focus {
    outline: 2px solid #6ba8d6 !important;
    outline-offset: 2px !important;
}

</style>
""", unsafe_allow_html=True)

# Session state defaults
state_defaults = {
    "page": "Dashboard", "register_camera_images": [], "register_camera_counter": 0,
    "register_daily_tracking": False, "register_dose_quantity": 1.0, "register_doses_per_day": 1,
    "ocr_text": "", "ocr_scanned": False, "identify_result_bytes": None,
    "identify_reference_result": None, "reset_register_form": False,
}
for key, value in state_defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value

# Helpers
def page_heading(title, subtitle):
    st.markdown(f'<div class="main-title">{title}</div><div class="main-subtitle">{subtitle}</div>', unsafe_allow_html=True)

def section_heading(title):
    st.markdown(f'<div class="section-title">{title}</div>', unsafe_allow_html=True)

def stat_card(title, value, note=""):
    st.markdown(f'''<div class="stat-card"><div class="stat-label">{title}</div><div class="stat-value">{value}</div><div class="stat-note">{note}</div></div>''', unsafe_allow_html=True)

def get_expiry_status(expiry_date):
    if not expiry_date:
        return "Unknown"
    try:
        exp = datetime.strptime(str(expiry_date), "%Y-%m-%d").date()
        days = (exp - date.today()).days
        if days < 0:
            return "Expired"
        if days <= 30:
            return "Expiring Soon"
        return "Valid"
    except Exception:
        return "Unknown"

def format_date(value):
    if not value:
        return "Not specified"
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").strftime("%d %b %Y")
    except Exception:
        return str(value)

def safe_date_input(value, fallback=None):
    if not value:
        return fallback or date.today()
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except Exception:
        return fallback or date.today()


def get_images(medicine):
    image_data = medicine.get("images")
    if not image_data:
        return []
    if isinstance(image_data, list):
        return image_data
    try:
        parsed = json.loads(image_data)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []

def display_medicine_images(medicine):
    paths = get_images(medicine)
    valid = [p for p in paths if isinstance(p, str) and os.path.exists(p)]
    if not valid:
        st.caption("No reference photos saved or photo files unavailable.")
        return
    cols = st.columns(min(3, len(valid)))
    for i, path in enumerate(valid):
        with cols[i % len(cols)]:
            st.image(path, caption=f"Reference photo {i + 1}", use_container_width=True)

def display_medicine_card(medicine):
    status = get_expiry_status(medicine.get("expiry_date"))
    qty = int(medicine.get("quantity", 0) or 0)
    limit = int(medicine.get("low_stock_limit", 0) or 0)
    with st.container(border=True):
        st.subheader(medicine.get("name", "Medicine"))
        st.caption(f"{medicine.get('brand') or 'Brand not specified'} | {medicine.get('strength') or 'Strength not specified'}")
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Quantity", qty)
        with c2:
            st.write("**Expiry**")
            st.write(format_date(medicine.get("expiry_date")))
        with c3:
            st.write("**Stock status**")
            if qty <= limit:
                st.warning("Low Stock")
            else:
                st.success("Available")
        st.write(f"**Expiry status:** {status}")
        if status == "Expired":
            st.error("Expired medicine — do not use.")
        elif status == "Expiring Soon":
            st.warning("Expiry is within 30 days.")
        elif status == "Unknown":
            st.info("Expiry date not registered.")

def get_member_name(member_id, members):
    if member_id is None:
        return "Unassigned"
    for member in members:
        if member["id"] == member_id:
            return member["name"]
    return "Unassigned"

def reset_camera_images():
    st.session_state.register_camera_images = []
    st.session_state.register_camera_counter = 0

def parse_expiry_date(raw_expiry):
    if not raw_expiry:
        return None
    raw = str(raw_expiry).strip()
    formats = ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%Y/%m/%d", "%Y-%m-%d", "%b %Y", "%B %Y")
    for fmt in formats:
        try:
            parsed = datetime.strptime(raw, fmt).date()
            if fmt in ("%b %Y", "%B %Y"):
                last_day = calendar.monthrange(parsed.year, parsed.month)[1]
                return date(parsed.year, parsed.month, last_day)
            return parsed
        except ValueError:
            continue
    # OCR often detects MM/YYYY or MM-YYYY. Treat expiry as last day of month.
    match = re.fullmatch(r"(\d{1,2})[/-](\d{4})", raw)
    if match:
        month, year = int(match.group(1)), int(match.group(2))
        if 1 <= month <= 12:
            return date(year, month, calendar.monthrange(year, month)[1])
    return None

# Sidebar navigation (stable widget state to prevent double-click glitches)
pages = ["Dashboard", "Medication Tracker", "Identify Medicine", "Medicine Library", "Register Medicine", "Family Members", "Stock & Refills", "Expiry Alerts"]

if "navigation_radio" not in st.session_state:
    st.session_state.navigation_radio = st.session_state.page if st.session_state.page in pages else "Dashboard"

def sync_page_from_navigation():
    st.session_state.page = st.session_state.navigation_radio

with st.sidebar:
    st.title("SmartMed")
    st.caption("Household Medicine Manager")
    st.divider()
    st.radio(
        "Navigation",
        pages,
        key="navigation_radio",
        on_change=sync_page_from_navigation,
    )
    st.divider()
    st.caption("AI-assisted household medicine management")

# Load database data
# Convert sqlite3.Row results into normal dictionaries. sqlite3.Row supports
# indexing but does NOT support .get(), which caused the dashboard crash.
def row_to_dict(row):
    if row is None:
        return {}
    if isinstance(row, dict):
        return row
    try:
        return dict(row)
    except (TypeError, ValueError):
        return row

medicines = [row_to_dict(m) for m in (db.get_medicines() or [])]
family_members = [row_to_dict(m) for m in (db.get_family_members() or [])]
stats = row_to_dict(db.get_dashboard_stats() or {})

# Dashboard
if st.session_state.page == "Dashboard":
    page_heading("Dashboard", "Your family's medicines, organized in one place.")
    c1, c2, c3, c4 = st.columns(4)
    with c1: stat_card("Total Medicines", stats.get("total_medicines", len(medicines)), "Registered medicines")
    with c2: stat_card("Family Members", stats.get("total_members", len(family_members)), "Family profiles")
    with c3: stat_card("Low Stock", stats.get("low_stock", sum(int(m.get("quantity", 0)) <= int(m.get("low_stock_limit", 0)) for m in medicines)), "Need refill attention")
    with c4: stat_card("Expiry Alerts", stats.get("expired", 0) + stats.get("expiring_soon", 0), "Expired or expiring soon")
    st.write("")
    section_heading("Quick Actions")
    with st.container(key="quick_actions"):
        a, b, c = st.columns(3)
        if a.button("Identify Medicine", use_container_width=True):
            st.session_state.page = "Identify Medicine"
            st.session_state.navigation_radio = "Identify Medicine"
            st.rerun()
        if b.button("Register Medicine", use_container_width=True):
            st.session_state.page = "Register Medicine"
            st.session_state.navigation_radio = "Register Medicine"
            st.rerun()
        if c.button("Manage Family", use_container_width=True):
            st.session_state.page = "Family Members"
            st.session_state.navigation_radio = "Family Members"
            st.rerun()
    st.write("")
    left, right = st.columns([1.4, 1])
    with left:
        section_heading("Recently Registered Medicines")
        if medicines:
            for med in medicines[:5]: display_medicine_card(med)
        else: st.info("No medicines registered yet.")
    with right:
        section_heading("Attention Required")
        attention = [m for m in medicines if get_expiry_status(m.get("expiry_date")) in ("Expired", "Expiring Soon") or (m.get("daily_tracking") and int(m.get("quantity", 0)) <= int(m.get("low_stock_limit", 0)))]
        if attention:
            for med in attention[:5]:
                with st.container(border=True):
                    st.markdown(f"**{med['name']}**")
                    st.caption(f"Expiry: {get_expiry_status(med.get('expiry_date'))} · Quantity: {med.get('quantity', 0)}")
        else: st.success("No immediate alerts.")

# Daily Medication Tracker
elif st.session_state.page == "Medication Tracker":
    page_heading("Medication Tracker", "A simple daily checklist for medicines marked as regular medication.")
    tracked = [m for m in medicines if m.get("daily_tracking")]
    if not tracked:
        st.info("No medicines have daily tracking enabled yet. Enable it when registering a regular medicine.")
    else:
        today_key = date.today().isoformat()
        logs = { (r["medicine_id"], r["scheduled_time"]): row_to_dict(r) for r in db.get_daily_logs(today_key) }
        scheduled = []
        for med in tracked:
            try: times = json.loads(med.get("schedule_times") or "[]")
            except Exception: times = []
            if not times: times = ["09:00"]
            for tm in times:
                scheduled.append((tm, med))
        scheduled.sort(key=lambda item: item[0])
        completed = sum(1 for tm, med in scheduled if logs.get((med["id"], tm), {}).get("status") == "Taken")
        c1, c2, c3 = st.columns(3)
        c1.metric("Scheduled doses", len(scheduled))
        c2.metric("Taken", completed)
        c3.metric("Remaining", len(scheduled)-completed)
        st.progress(completed / len(scheduled) if scheduled else 0, text=f"{completed} of {len(scheduled)} doses marked taken")
        st.divider()
        section_heading("Today's Schedule")
        for tm, med in scheduled:
            key = (med["id"], tm)
            status = logs.get(key, {}).get("status", "Pending")
            member = get_member_name(med.get("family_member_id"), family_members)
            with st.container(border=True):
                col_a, col_b = st.columns([3, 1])
                with col_a:
                    st.markdown(f"### {tm} · {med['name']}")
                    st.caption(f"{member} | {med.get('strength') or 'Strength not specified'} | Dose: {med.get('dose_quantity', 1)}")
                    if status == "Taken": st.success("Dose marked taken")
                    elif status == "Skipped": st.warning("Dose skipped")
                    else: st.info("Dose pending — confirm only after it is taken")
                with col_b:
                    if status != "Taken":
                        if st.button("Mark as Taken", key=f"taken_{med['id']}_{tm}", type="primary", use_container_width=True):
                            db.record_dose(med["id"], today_key, tm, "Taken", float(med.get("dose_quantity", 1) or 1))
                            st.success("Dose recorded and stock updated.")
                            st.rerun()
                    if status == "Pending":
                        if st.button("Skip Dose", key=f"skip_{med['id']}_{tm}", use_container_width=True):
                            db.record_dose(med["id"], today_key, tm, "Skipped", float(med.get("dose_quantity", 1) or 1))
                            st.rerun()
        st.caption("Stock is deducted only when a dose is confirmed as Taken. This tracker is a record, not a medical instruction; follow the prescribed schedule and ask a clinician about missed doses.")
        st.divider()
        section_heading("Tracked Medicines & Remaining Stock")
        for med in tracked:
            quantity = int(med.get("quantity", 0) or 0)
            daily_amount = float(med.get("dose_quantity", 1) or 1) * int(med.get("doses_per_day", 1) or 1)
            days_left = quantity / daily_amount if daily_amount > 0 else None
            with st.container(border=True):
                st.markdown(f"**{med['name']}**")
                st.caption(f"{get_member_name(med.get('family_member_id'), family_members)} · {quantity} remaining")
                if days_left is not None: st.write(f"Estimated stock duration: **{days_left:.1f} days**")
                if quantity <= int(med.get("low_stock_limit", 0) or 0): st.warning("Low stock — refill may be needed.")

# Identify medicine
elif st.session_state.page == "Identify Medicine":
    from medicine_matcher import match_registered_medicines, match_label
    page_heading("Identify Medicine", "Compare a photo with the medicines registered in your household.")
    st.info("The uploaded photo is compared only with medicines and reference photos registered in your household library.")
    cam_tab, upload_tab = st.tabs(["Take Photo", "Upload Image"])
    camera_image = uploaded_image = None
    with cam_tab: camera_image = st.camera_input("Capture medicine", key="identify_camera")
    with upload_tab: uploaded_image = st.file_uploader("Upload a medicine image", type=["jpg", "jpeg", "png"], key="identify_upload")
    image_input = camera_image if camera_image is not None else uploaded_image
    if image_input is not None:
        st.image(image_input, caption="Image to analyze", width=420)
        if st.button("Compare With My Registered Medicines", type="primary", use_container_width=True):
            image_bytes = image_input.getvalue()
            if medicines:
                with st.spinner("Comparing with saved photos. This may take a while the first time..."):
                    reference_result = match_registered_medicines(image_bytes, medicines, get_images)
            else:
                reference_result = {"success": True, "matches": [], "message": "No medicines registered yet."}
            st.session_state.identify_result_bytes = image_bytes
            st.session_state.identify_reference_result = reference_result
            st.rerun()
    current_bytes = image_input.getvalue() if image_input is not None else None
    previous_bytes = st.session_state.get("identify_result_bytes")
    show_results = previous_bytes is not None and current_bytes is not None and previous_bytes == current_bytes and st.session_state.get("identify_reference_result") is not None
    if show_results:
        st.divider(); section_heading("Registered Medicine Photo Matches")
        result = st.session_state.identify_reference_result
        matches = result.get("matches", []) if result.get("success") else []
        if result.get("error"): st.error(result["error"])
        elif matches:
            st.caption("Similarity is a heuristic score—not a probability or confirmation of identity.")
            for rank, item in enumerate(matches[:3], start=1):
                med = item["medicine"]
                with st.container(border=True):
                    st.markdown(f"### {rank}. {med['name']}")
                    st.write(match_label(item["score"]))
                    st.progress(max(0, min(100, int(item["score"]))), text=f"Similarity score: {item['score']:.1f}%")
                    st.caption(f"Image similarity: {item.get('visual_score', 0):.1f}% · OCR text similarity: {item.get('text_score', item.get('text', 0)):.1f}%")
                    st.write(f"Brand: {med.get('brand') or 'Not specified'}")
                    st.write(f"Strength: {med.get('strength') or 'Not specified'}")
                    st.write(f"Assigned to: {get_member_name(med.get('family_member_id'), family_members)}")
                    st.write(f"Quantity in library: {med.get('quantity', 0)}")
                    st.write(f"Expiry: {format_date(med.get('expiry_date'))}")
                    path = item.get("matched_reference")
                    if path and os.path.exists(path): st.image(path, caption="Closest saved reference photo", width=320)
            best = matches[0]
            if best["score"] >= 75: st.success(f"Closest registered reference: {best['medicine']['name']}. Verify it carefully.")
            elif best["score"] >= 55: st.warning(f"Possible visual match: {best['medicine']['name']}. This is not enough to confirm identity.")
            else: st.error("No reliable match. Please do not identify or take medicine based on this result.")
            if not result.get("embedder_available", False): st.info("Image embedding model was unavailable. Matching may have used local image features only.")
        else: st.warning(result.get("message", "No registered medicine photos could be compared."))
        st.warning("Photo similarity is not confirmation of medicine identity. Verify the printed name and strength on the packaging; ask a pharmacist if uncertain.")
    elif image_input is None: st.info("Capture or upload an image to begin.")
    st.divider(); section_heading("Saved Medicine References")
    if medicines:
        for med in medicines:
            with st.expander(med["name"]):
                display_medicine_images(med)
                st.write("Brand:", med.get("brand") or "Not specified")
                st.write("Strength:", med.get("strength") or "Not specified")
                st.write("Expiry:", format_date(med.get("expiry_date")))
    else: st.info("Register medicines with reference photos to build your library.")
    st.warning("Visual matching cannot safely verify medicine identity, particularly plain pills or cut pieces.")

# Medicine library
elif st.session_state.page == "Medicine Library":
    page_heading("Medicine Library", "View and manage your household medicine collection.")
    query = st.text_input("Search medicines", placeholder="Search name or brand...")
    filtered = medicines
    if query:
        q = query.lower()
        filtered = [m for m in medicines if q in (m.get("name") or "").lower() or q in (m.get("brand") or "").lower()]
    if filtered:
        st.caption(f"{len(filtered)} medicine(s) found")
        for med in filtered:
            with st.expander(med["name"]):
                c1, c2 = st.columns(2)
                with c1:
                    st.write("Brand:", med.get("brand") or "Not specified")
                    st.write("Strength:", med.get("strength") or "Not specified")
                    st.write("Form:", med.get("category") or "Not specified")
                    st.write("Batch:", med.get("batch_number") or "Not specified")
                with c2:
                    st.write("Expiry:", format_date(med.get("expiry_date")))
                    st.write("Purchase:", format_date(med.get("purchase_date")))
                    st.write("Quantity:", med.get("quantity", 0))
                    st.write("Assigned to:", get_member_name(med.get("family_member_id"), family_members))
                section_heading("Reference Images"); display_medicine_images(med)
                if med.get("notes"): st.write("Notes:", med["notes"])

                st.divider()
                with st.expander("Edit Medicine Details"):
                    member_options_edit = {"Unassigned": None}
                    for family_member in family_members:
                        member_options_edit[family_member["name"]] = family_member["id"]
                    current_member_name = get_member_name(med.get("family_member_id"), family_members)
                    if current_member_name not in member_options_edit:
                        current_member_name = "Unassigned"
                    category_options = ["Tablet", "Capsule", "Syrup", "Injection", "Cream", "Drops", "Powder", "Other"]
                    current_category = med.get("category") if med.get("category") in category_options else "Other"
                    expiry_present_default = bool(med.get("expiry_date"))
                    current_schedule = []
                    try:
                        current_schedule = json.loads(med.get("schedule_times") or "[]")
                    except Exception:
                        current_schedule = []
                    time_choices = [f"{h:02d}:{minute:02d}" for h in range(6, 23) for minute in (0, 30)]
                    current_freq = max(1, min(4, int(med.get("doses_per_day") or 1)))
                    with st.form(f"edit_medicine_form_{med['id']}"):
                        e1, e2 = st.columns(2)
                        with e1:
                            edit_name = st.text_input("Medicine Name *", value=med.get("name") or "", key=f"edit_med_name_{med['id']}")
                            edit_brand = st.text_input("Brand / Manufacturer", value=med.get("brand") or "", key=f"edit_med_brand_{med['id']}")
                            edit_strength = st.text_input("Strength", value=med.get("strength") or "", key=f"edit_med_strength_{med['id']}")
                            edit_category = st.selectbox("Medicine Form", category_options, index=category_options.index(current_category), key=f"edit_med_category_{med['id']}")
                            edit_batch = st.text_input("Batch Number", value=med.get("batch_number") or "", key=f"edit_med_batch_{med['id']}")
                        with e2:
                            edit_purchase = st.date_input("Purchase Date", value=safe_date_input(med.get("purchase_date")), key=f"edit_med_purchase_{med['id']}")
                            edit_quantity = st.number_input("Quantity Available", min_value=0, step=1, value=int(med.get("quantity") or 0), key=f"edit_med_quantity_{med['id']}")
                            edit_low_stock = st.number_input("Low Stock Alert At", min_value=0, step=1, value=int(med.get("low_stock_limit") or 0), key=f"edit_med_low_{med['id']}")
                            edit_member = st.selectbox("Medicine belongs to", list(member_options_edit.keys()), index=list(member_options_edit.keys()).index(current_member_name), key=f"edit_med_member_{med['id']}")
                        edit_expiry_enabled = st.checkbox("Expiry date available", value=expiry_present_default, key=f"edit_med_expiry_enable_{med['id']}")
                        edit_expiry = st.date_input("Expiry Date", value=safe_date_input(med.get("expiry_date")), key=f"edit_med_expiry_{med['id']}") if edit_expiry_enabled else None
                        edit_notes = st.text_area("Notes", value=med.get("notes") or "", key=f"edit_med_notes_{med['id']}")
                        edit_tracking = st.checkbox("Enable daily medication tracking", value=bool(med.get("daily_tracking")), key=f"edit_med_tracking_{med['id']}")
                        if edit_tracking:
                            edit_freq = st.selectbox("Doses per day", [1, 2, 3, 4], index=current_freq-1, key=f"edit_med_freq_{med['id']}")
                            edit_dose = st.number_input("Units per dose", min_value=1, step=1, value=max(1, int(float(med.get("dose_quantity") or 1))), key=f"edit_med_dose_{med['id']}")
                            edit_times = []
                            default_times = ["09:00", "18:00", "19:00", "21:00"]
                            for i in range(edit_freq):
                                old_time = current_schedule[i] if i < len(current_schedule) and current_schedule[i] in time_choices else default_times[i]
                                edit_times.append(st.selectbox(f"Dose time {i+1}", time_choices, index=time_choices.index(old_time), key=f"edit_med_time_{med['id']}_{i}"))
                        else:
                            edit_freq, edit_dose, edit_times = 1, 1, []
                        save_edit = st.form_submit_button("Save Changes", type="primary", use_container_width=True)
                    if save_edit:
                        if not edit_name.strip():
                            st.error("Medicine name is required.")
                        elif edit_tracking and len(set(edit_times)) != len(edit_times):
                            st.error("Choose a different time for each scheduled dose.")
                        else:
                            db.update_medicine_details(
                                med["id"], edit_name.strip(), edit_brand.strip(), edit_strength.strip(),
                                edit_category, edit_batch.strip(),
                                edit_expiry.strftime("%Y-%m-%d") if edit_expiry else None,
                                edit_purchase.strftime("%Y-%m-%d"), int(edit_quantity), int(edit_low_stock),
                                member_options_edit[edit_member], edit_notes.strip(), edit_tracking,
                                float(edit_dose), int(edit_freq), edit_times if edit_tracking else []
                            )
                            st.success("Medicine details updated.")
                            st.rerun()

                if st.button("Delete Medicine", key=f"delete_med_{med['id']}"):
                    db.delete_medicine(med["id"]); st.success("Medicine deleted."); st.rerun()
    else: st.info("No medicines found.")

# Register medicine
elif st.session_state.page == "Register Medicine":
    page_heading("Register Medicine", "Capture photos, extract details, review them, and save to your household library.")
    section_heading("Medicine Photos")
    st.caption("Photograph the box, front/back of strip, or label. Add multiple angles where possible.")
    camera_tab, upload_tab = st.tabs(["Take Photo", "Upload Photos"])
    uploaded_photos = []
    with camera_tab:
        camera_photo = st.camera_input("Capture medicine photo", key=f"register_camera_{st.session_state.register_camera_counter}")
        if camera_photo is not None:
            st.image(camera_photo, caption="Current capture", width=350)
            if st.button("Add Captured Photo", key=f"add_photo_{st.session_state.register_camera_counter}"):
                st.session_state.register_camera_images.append(camera_photo.getvalue()); st.session_state.register_camera_counter += 1; st.rerun()
        if st.session_state.register_camera_images:
            section_heading("Captured Photos")
            cols = st.columns(3)
            for i, image_bytes in enumerate(st.session_state.register_camera_images):
                with cols[i % 3]: st.image(image_bytes, caption=f"Photo {i + 1}", use_container_width=True)
            if st.button("Clear Captured Photos"):
                reset_camera_images(); st.session_state.ocr_text = ""; st.session_state.ocr_scanned = False; st.rerun()
    with upload_tab:
        uploaded_photos = st.file_uploader("Upload medicine photos", type=["jpg", "jpeg", "png"], accept_multiple_files=True, key="register_upload")
        if uploaded_photos:
            cols = st.columns(3)
            for i, photo in enumerate(uploaded_photos):
                with cols[i % 3]: st.image(photo, caption=photo.name, use_container_width=True)
    all_photos = list(st.session_state.register_camera_images)
    if uploaded_photos: all_photos.extend(uploaded_photos)
    st.info(f"{len(all_photos)} photo(s) selected.")
    defaults = {
        "register_name": "", "register_brand": "", "register_strength": "", "register_batch": "",
        "register_category": "Tablet", "register_expiry_enabled": False, "register_expiry_date": date.today(),
        "register_purchase_date": date.today(), "register_quantity": 1, "register_low_stock": 5,
        "register_daily_tracking": False, "register_dose_quantity": 1.0, "register_doses_per_day": 1,
        "register_member": "Unassigned", "register_notes": "", "ocr_text": "", "ocr_scanned": False,
    }
    if st.session_state.get("reset_register_form"):
        for key, value in defaults.items(): st.session_state[key] = value
        st.session_state.reset_register_form = False
    for key, value in defaults.items():
        if key not in st.session_state: st.session_state[key] = value
    st.divider(); section_heading("Automatic Text Extraction")
    st.caption("OCR reads packaging. Please check and correct all extracted fields.")
    if st.button("Scan Selected Photos and Fill Details", type="primary", disabled=not all_photos):
        texts, errors = [], []
        with st.spinner("Reading medicine packaging..."):
            for number, photo in enumerate(all_photos, start=1):
                try:
                    stream = BytesIO(photo if isinstance(photo, bytes) else photo.getvalue())
                    scan = analyze_medicine_image(stream)
                    if scan.get("success") and scan.get("text"): texts.append(scan["text"])
                    elif scan.get("error"): errors.append(f"Photo {number}: {scan['error']}")
                except Exception as exc: errors.append(f"Photo {number}: {exc}")
        combined = "\n".join(texts)
        st.session_state.ocr_text = combined; st.session_state.ocr_scanned = True
        if combined:
            try:
                from ocr import extract_medicine_details
                detected = extract_medicine_details(combined) or {}
            except Exception: detected = {}
            if detected.get("name"): st.session_state.register_name = detected["name"]
            if detected.get("brand"): st.session_state.register_brand = detected["brand"]
            if detected.get("strength"): st.session_state.register_strength = detected["strength"]
            if detected.get("batch_number"): st.session_state.register_batch = detected["batch_number"]
            categories = ["Tablet", "Capsule", "Syrup", "Injection", "Cream", "Drops", "Powder", "Other"]
            if detected.get("category") in categories: st.session_state.register_category = detected["category"]
            expiry_detected = parse_expiry_date(detected.get("expiry_date"))
            if expiry_detected:
                st.session_state.register_expiry_enabled = True; st.session_state.register_expiry_date = expiry_detected
            st.success("OCR finished. Review the detected details below.")
        else: st.warning("No readable text detected. Try a clearer photo or enter details manually.")
        if errors:
            with st.expander("OCR issues"): st.write("\n".join(errors))
    if st.session_state.ocr_scanned and st.session_state.ocr_text:
        with st.expander("View text detected from packaging"): st.text(st.session_state.ocr_text)
    st.divider()
    section_heading("Medication Tracking (Optional)")
    daily_tracking = st.checkbox("Enable daily medication tracking for this medicine", key="register_daily_tracking", help="Turn this on only for medicines taken regularly as prescribed. Occasional medicines can leave it off.")
    schedule_times = []
    if daily_tracking:
        st.info("Daily tracking adds a checklist and deducts stock only when a dose is marked Taken.")
        freq = st.selectbox("Doses per day", [1, 2, 3, 4], key="register_doses_per_day")
        dose_quantity = st.number_input("Tablets / units per dose", min_value=1, step=1, key="register_dose_quantity")
        time_choices = [f"{h:02d}:{m:02d}" for h in range(6, 23) for m in (0, 30)]
        for i in range(int(freq)):
            schedule_times.append(st.selectbox(f"Reminder time {i+1}", time_choices, index=[6, 18, 26, 30][i], key=f"register_schedule_{i}"))
        if len(set(schedule_times)) != len(schedule_times): st.warning("Choose a different time for each scheduled dose.")
    else:
        dose_quantity = 1.0
        freq = 1
    members = [row_to_dict(m) for m in (db.get_family_members() or [])]
    member_options = {"Unassigned": None}
    for member in members: member_options[member["name"]] = member["id"]
    if st.session_state.register_member not in member_options: st.session_state.register_member = "Unassigned"
    expiry_known = st.checkbox("I have an expiry date (optional)", key="register_expiry_enabled")
    expiry_value = st.date_input("Expiry Date", key="register_expiry_date", help="OCR may detect this. Please verify it.") if expiry_known else None
    if not expiry_known: st.caption("Leave unchecked if the expiry date is unknown.")
    with st.form("register_medicine_form"):
        section_heading("Review Medicine Information")
        st.caption("OCR-filled fields are editable. Check them against the medicine packaging.")
        col1, col2 = st.columns(2)
        with col1:
            medicine_name = st.text_input("Medicine Name *", key="register_name")
            brand = st.text_input("Brand / Manufacturer", key="register_brand")
            strength = st.text_input("Strength", key="register_strength")
            category = st.selectbox("Medicine Form", ["Tablet", "Capsule", "Syrup", "Injection", "Cream", "Drops", "Powder", "Other"], key="register_category")
        with col2:
            batch = st.text_input("Batch Number", key="register_batch")
            purchase = st.date_input("Purchase Date", key="register_purchase_date")
            quantity = st.number_input("Quantity Available", min_value=0, step=1, key="register_quantity")
            low_stock_limit = st.number_input("Low Stock Alert At", min_value=0, step=1, key="register_low_stock", help="Used for refill alerts only if daily tracking is enabled.")
        section_heading("Family Member")
        assigned_member = st.selectbox("Medicine belongs to", list(member_options.keys()), key="register_member")
        section_heading("Additional Information")
        notes = st.text_area("Notes", key="register_notes")
        save = st.form_submit_button("Save Medicine", type="primary", use_container_width=True)
    if save:
        if not medicine_name.strip(): st.error("Medicine name is required.")
        else:
            saved_images = db.save_medicine_images(all_photos)
            member_id = member_options[assigned_member]
            db.add_medicine(medicine_name.strip(), brand.strip(), strength.strip(), category, batch.strip(), expiry_value.strftime("%Y-%m-%d") if expiry_value else None, purchase.strftime("%Y-%m-%d"), int(quantity), int(low_stock_limit), member_id, notes.strip(), saved_images, daily_tracking, float(dose_quantity), int(freq), schedule_times)
            reset_camera_images(); st.session_state.reset_register_form = True
            st.success(f"{medicine_name} registered successfully!"); st.rerun()

# Family members
elif st.session_state.page == "Family Members":
    page_heading("Family Members", "Manage family profiles and their assigned medicines.")
    section_heading("Add Family Member")
    with st.form("add_family_form"):
        c1, c2 = st.columns(2)
        with c1:
            member_name = st.text_input("Full Name")
            relationship = st.selectbox("Relationship", ["Self", "Parent", "Grandparent", "Spouse", "Child", "Sibling", "Other"])
        with c2:
            member_age = st.number_input("Age", min_value=0, max_value=120, value=18)
            member_notes = st.text_area("Notes")
        add = st.form_submit_button("Add Family Member", type="primary", use_container_width=True)
    if add:
        if not member_name.strip(): st.error("Name is required.")
        else: db.add_family_member(member_name.strip(), relationship, int(member_age), member_notes.strip()); st.success("Family member added."); st.rerun()
    st.divider(); section_heading("Your Family")
    family_members = [row_to_dict(m) for m in (db.get_family_members() or [])]
    if family_members:
        for member in family_members:
            with st.expander(f"{member['name']} — {member['relationship']}"):
                assigned = [m for m in medicines if m.get("family_member_id") == member["id"]]
                st.write("Age:", member.get("age")); st.write("Relationship:", member.get("relationship")); st.write("Assigned medicines:", len(assigned))
                if member.get("notes"): st.write("Notes:", member["notes"])
                if assigned:
                    section_heading("Assigned Medicines")
                    for med in assigned: st.write(f"{med['name']} — Quantity: {med.get('quantity', 0)}")
                st.divider(); section_heading("Edit Profile")
                relationship_options = ["Self", "Parent", "Grandparent", "Spouse", "Child", "Sibling", "Other"]
                current_relation = member.get("relationship") if member.get("relationship") in relationship_options else "Other"
                with st.form(f"edit_member_{member['id']}"):
                    edit_name = st.text_input("Name", value=member["name"])
                    edit_relation = st.selectbox("Relationship", relationship_options, index=relationship_options.index(current_relation))
                    edit_age = st.number_input("Age", min_value=0, max_value=120, value=int(member.get("age") or 18), key=f"edit_age_{member['id']}")
                    edit_notes = st.text_area("Notes", value=member.get("notes") or "", key=f"edit_notes_{member['id']}")
                    update = st.form_submit_button("Update Profile")
                if update:
                    db.update_family_member(member["id"], edit_name.strip(), edit_relation, int(edit_age), edit_notes.strip()); st.success("Profile updated."); st.rerun()
                if st.button("Delete Family Member", key=f"delete_member_{member['id']}"):
                    db.delete_family_member(member["id"]); st.success("Family member deleted."); st.rerun()
    else: st.info("No family members added yet.")

# Stock and refills
elif st.session_state.page == "Stock & Refills":
    page_heading("Stock & Refills", "Stock management for medicines with daily tracking enabled.")
    with st.expander("Set up daily tracking for an already registered medicine"):
        if medicines:
            setup_options = {f"{m['name']} (ID {m['id']})": m for m in medicines}
            setup_label = st.selectbox("Choose medicine", list(setup_options.keys()), key="existing_tracking_medicine")
            setup_med = setup_options[setup_label]
            enabled_existing = st.checkbox("Enable daily tracking", value=bool(setup_med.get("daily_tracking")), key=f"existing_tracking_enabled_{setup_med['id']}")
            if enabled_existing:
                setup_freq = st.selectbox("Doses per day", [1, 2, 3, 4], index=max(0, min(3, int(setup_med.get("doses_per_day", 1))-1)), key=f"existing_tracking_frequency_{setup_med['id']}")
                setup_dose = st.number_input("Units per dose", min_value=1, step=1, value=max(1, int(float(setup_med.get("dose_quantity", 1) or 1))), key=f"existing_tracking_dose_{setup_med['id']}")
                times_options = [f"{h:02d}:{m:02d}" for h in range(6, 23) for m in (0, 30)]
                old_times = []
                try: old_times = json.loads(setup_med.get("schedule_times") or "[]")
                except Exception: old_times = []
                default_indices = [6, 18, 26, 30]
                setup_times = []
                for i in range(int(setup_freq)):
                    old_time = old_times[i] if i < len(old_times) and old_times[i] in times_options else times_options[default_indices[i]]
                    setup_times.append(st.selectbox(f"Dose time {i+1}", times_options, index=times_options.index(old_time), key=f"existing_tracking_time_{setup_med['id']}_{i}"))
                if len(set(setup_times)) != len(setup_times): st.warning("Choose a different time for each dose.")
            else:
                setup_freq, setup_dose, setup_times = 1, 1, []
                st.caption("Daily reminders and stock deduction will be disabled for this medicine.")
            if st.button("Save Tracking Settings", type="primary", key=f"save_tracking_{setup_med['id']}"):
                if enabled_existing and len(set(setup_times)) != len(setup_times):
                    st.error("Choose a different time for each dose.")
                else:
                    db.update_medicine_tracking(setup_med["id"], enabled_existing, setup_dose, setup_freq, setup_times if enabled_existing else [])
                    st.success("Tracking settings saved.")
                    st.rerun()
        else:
            st.info("Register a medicine first.")
    tracked_medicines = [m for m in medicines if m.get("daily_tracking")]
    section_heading("Low Stock Medicines")
    low = [m for m in tracked_medicines if int(m.get("quantity", 0)) <= int(m.get("low_stock_limit", 0))]
    if low:
        for med in low: st.warning(f"{med['name']} — {med.get('quantity', 0)} remaining")
    else: st.success("No low-stock medicines.")
    st.divider(); section_heading("Update Quantity")
    if medicines:
        options = {f"{m['name']} (ID {m['id']})": m["id"] for m in medicines}
        chosen = st.selectbox("Select medicine", list(options.keys()))
        chosen_id = options[chosen]; chosen_med = row_to_dict(db.get_medicine_by_id(chosen_id))
        if chosen_med:
            st.write(f"Current quantity: **{chosen_med['quantity']}**")
            with st.form("update_stock_form"):
                new_qty = st.number_input("New Quantity", min_value=0, value=int(chosen_med["quantity"]), step=1)
                update_stock = st.form_submit_button("Update Stock", type="primary", use_container_width=True)
            if update_stock: db.update_medicine_quantity(chosen_id, int(new_qty)); st.success("Stock updated successfully."); st.rerun()
    else: st.info("No medicines with daily tracking enabled. Enable tracking when registering a regular medicine to manage its stock here.")
    st.divider(); section_heading("Tracked Medicines")
    for med in tracked_medicines: display_medicine_card(med)
    if medicines and not tracked_medicines: st.caption("Occasional medicines are excluded from automatic stock alerts.")

# Expiry alerts
elif st.session_state.page == "Expiry Alerts":
    page_heading("Expiry Alerts", "Monitor expired and soon-to-expire medicines.")
    expired, expiring, valid, unknown = [], [], [], []
    for med in medicines:
        status = get_expiry_status(med.get("expiry_date"))
        if status == "Expired": expired.append(med)
        elif status == "Expiring Soon": expiring.append(med)
        elif status == "Valid": valid.append(med)
        else: unknown.append(med)
    c1, c2, c3 = st.columns(3)
    with c1: stat_card("Expired", len(expired), "Past expiry date")
    with c2: stat_card("Expiring Soon", len(expiring), "Within 30 days")
    with c3: stat_card("Valid", len(valid), "More than 30 days")
    st.write(""); section_heading("Expired Medicines")
    if expired:
        for med in expired: st.error(f"{med['name']} — Expired on {format_date(med.get('expiry_date'))}")
    else: st.success("No expired medicines.")
    st.divider(); section_heading("Expiring Within 30 Days")
    if expiring:
        for med in expiring: st.warning(f"{med['name']} — Expires on {format_date(med.get('expiry_date'))}")
    else: st.success("No medicines expiring within 30 days.")
    st.divider(); section_heading("Valid Medicines")
    if valid:
        for med in valid: display_medicine_card(med)
    else: st.info("No valid medicines.")
    if unknown:
        st.divider(); section_heading("Expiry Date Not Available")
        for med in unknown: st.info(f"{med['name']} — Expiry date not registered")

st.markdown("""<div style="text-align:center;color:#98A3B5;font-size:12px;padding:30px 0 10px 0;">SmartMed | AI-Assisted Household Medicine Management</div>""", unsafe_allow_html=True)

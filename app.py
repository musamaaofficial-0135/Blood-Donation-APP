import os
import re
import html
import hashlib
import hmac
import secrets
from datetime import date, datetime
from typing import Optional

import streamlit as st
import pandas as pd
from supabase import create_client, Client
from groq import Groq

# ============================================================
# BloodConnect - Blood Donation Management System
# Main application file
# ============================================================

st.set_page_config(
    page_title="BloodConnect | Blood Donation",
    page_icon="🩸",
    layout="wide",
    initial_sidebar_state="expanded",
)

BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
REQUEST_STATUSES = ["Pending", "In Progress", "Fulfilled", "Cancelled"]
URGENCY_LEVELS = ["Normal", "Urgent", "Critical"]
NAV_ITEMS = [
    "Dashboard",
    "Register as Donor",
    "Find Donors",
    "Blood Requests",
    "AI Assistant",
    "Admin Login",
]

# -------------------------- Configuration --------------------------

def get_setting(section: str, key: str, default: Optional[str] = None):
    """Read a setting from Streamlit secrets first, then environment variables."""
    try:
        value = st.secrets.get(section, {}).get(key)
        if value not in (None, ""):
            return value
    except Exception:
        pass
    try:
        value = st.secrets.get(key)
        if value not in (None, ""):
            return value
    except Exception:
        pass
    return os.getenv(key, default)


def get_supabase() -> Client:
    url = get_setting("supabase", "url") or get_setting("", "SUPABASE_URL")
    key = (
        get_setting("supabase", "service_role_key")
        or get_setting("", "SUPABASE_SERVICE_ROLE_KEY")
    )
    if not url or not key:
        raise RuntimeError(
            "Supabase is not configured. Add SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY to Streamlit secrets."
        )
    return create_client(url, key)


def get_groq_client() -> Optional[Groq]:
    api_key = get_setting("groq", "api_key") or get_setting("", "GROQ_API_KEY")
    if not api_key:
        return None
    return Groq(api_key=api_key)


def load_css():
    css_path = os.path.join(os.path.dirname(__file__), "style.css")
    try:
        with open(css_path, "r", encoding="utf-8") as css_file:
            st.markdown(f"<style>{css_file.read()}</style>", unsafe_allow_html=True)
    except OSError:
        st.warning("style.css was not found. The app will use Streamlit's default styling.")


load_css()


# -------------------------- Database helpers --------------------------

@st.cache_resource
def supabase_client() -> Client:
    return get_supabase()


def db():
    return supabase_client()


def fetch_rows(table: str, limit: int = 1000):
    return db().table(table).select("*").limit(limit).execute().data or []


def insert_row(table: str, payload: dict):
    return db().table(table).insert(payload).execute()


def update_row(table: str, row_id: str, payload: dict):
    return db().table(table).update(payload).eq("id", row_id).execute()


def delete_row(table: str, row_id: str):
    return db().table(table).delete().eq("id", row_id).execute()


def safe_text(value) -> str:
    return html.escape(str(value or ""))


def normalize_phone(phone: str) -> str:
    return re.sub(r"[\s\-()]", "", phone.strip())


def valid_phone(phone: str) -> bool:
    cleaned = normalize_phone(phone)
    return bool(re.fullmatch(r"\+?[0-9]{10,15}", cleaned))


def valid_age(age: int) -> bool:
    return 18 <= age <= 65


def format_date(value) -> str:
    if not value:
        return "Not provided"
    try:
        return datetime.fromisoformat(str(value)).strftime("%d %b %Y")
    except (ValueError, TypeError):
        return str(value)


def get_donor_stats():
    donors = fetch_rows("donors")
    active = [d for d in donors if d.get("availability_status") == "Available"]
    requests = fetch_rows("blood_requests")
    pending = [
        r for r in requests
        if r.get("status") in ("Pending", "In Progress")
    ]
    return donors, active, requests, pending


def show_db_error(error: Exception):
    st.error(
        "Database operation failed. Please check your Supabase configuration "
        "and table setup."
    )
    with st.expander("Technical details"):
        st.code(str(error))


# -------------------------- UI helpers --------------------------

def metric_card(label: str, value, icon: str, detail: str = ""):
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-top">
                <span class="metric-icon">{icon}</span>
                <span class="metric-label">{safe_text(label)}</span>
            </div>
            <div class="metric-value">{safe_text(value)}</div>
            <div class="metric-detail">{safe_text(detail)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str):
    st.markdown(f'<div class="page-heading"><h1>{title}</h1><p>{subtitle}</p></div>',
                unsafe_allow_html=True)


def show_blood_group_badge(group: str):
    st.markdown(f'<span class="blood-badge">{safe_text(group)}</span>', unsafe_allow_html=True)


def donor_card(donor: dict):
    name = safe_text(donor.get("full_name", "Donor"))
    city = safe_text(donor.get("city", ""))
    area = safe_text(donor.get("area", ""))
    group = safe_text(donor.get("blood_group", ""))
    phone = safe_text(donor.get("phone", ""))
    last_donation = format_date(donor.get("last_donation_date"))
    location = ", ".join(part for part in [city, area] if part)
    contact_html = (
        f'<a class="contact-link" href="https://wa.me/{normalize_phone(str(donor.get("phone", "")).replace("+", ""))}" target="_blank">WhatsApp donor</a>'
        if donor.get("share_contact") and phone else
        '<span class="private-note">Contact details are private</span>'
    )
    st.markdown(
        f"""
        <div class="donor-card">
          <div class="donor-card-head">
            <div><div class="donor-name">{name}</div><div class="donor-location">📍 {safe_text(location)}</div></div>
            <span class="blood-badge">{group}</span>
          </div>
          <div class="donor-meta">Last donation: {safe_text(last_donation)}</div>
          <div class="donor-card-foot">{contact_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# -------------------------- Pages --------------------------

def dashboard_page():
    page_header("Find hope. Give blood. Save lives.", "A community platform connecting voluntary blood donors with people in need.")
    try:
        donors, active, requests, pending = get_donor_stats()
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            metric_card("Registered donors", len(donors), "👥", "Community members")
        with c2:
            metric_card("Available donors", len(active), "🩸", "Marked available")
        with c3:
            metric_card("Blood requests", len(requests), "📋", "All submitted requests")
        with c4:
            metric_card("Open requests", len(pending), "⏳", "Pending or in progress")

        st.markdown("### Blood group overview")
        if donors:
            counts = pd.DataFrame(donors)
            if "blood_group" in counts.columns:
                chart_data = (
                    counts["blood_group"].value_counts()
                    .reindex(BLOOD_GROUPS, fill_value=0)
                )
                st.bar_chart(chart_data, color="#dc2626")
        else:
            st.info("No donor registrations yet. Be the first to register.")
    except Exception as exc:
        show_db_error(exc)
        st.info("Once Supabase is configured and the database tables are created, dashboard statistics will appear.")

    st.markdown(
        """
        <div class="notice-card">
          <strong>Emergency reminder</strong>
          <p>For urgent blood requirements, contact the hospital blood bank or local emergency services immediately.
          BloodConnect helps people connect; it does not guarantee donor availability or blood supply.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def register_donor_page():
    page_header("Become a blood donor", "Your voluntary donation may help save a life.")
    with st.form("donor_registration_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            full_name = st.text_input("Full name *", max_chars=100)
            age = st.number_input("Age *", min_value=18, max_value=65, value=18)
            blood_group = st.selectbox("Blood group *", BLOOD_GROUPS)
            city = st.text_input("City *", max_chars=80)
            area = st.text_input("Area / locality", max_chars=100)
        with col2:
            phone = st.text_input("Mobile number *", placeholder="+923001234567")
            gender = st.selectbox("Gender (optional)", ["Prefer not to say", "Female", "Male", "Other"])
            has_donated_before = st.checkbox("I have donated blood before")
            last_donation = (
                st.date_input(
                    "Last blood donation date",
                    value=date.today(),
                    min_value=date(1950, 1, 1),
                    max_value=date.today(),
                )
                if has_donated_before else None
            )
            availability = st.selectbox("Availability status", ["Available", "Unavailable"])
        share_contact = st.checkbox(
            "I consent to share my phone number with people searching for donors."
        )
        confirm = st.checkbox("I confirm that the information provided is accurate and I am registering voluntarily.")
        submitted = st.form_submit_button("Submit donor registration", use_container_width=True)

    if submitted:
        if not full_name.strip() or not city.strip() or not phone.strip():
            st.error("Please complete all required fields.")
        elif not valid_phone(phone):
            st.error("Enter a valid phone number with country code, e.g. +923001234567.")
        elif not confirm:
            st.error("Please confirm your registration.")
        elif last_donation and last_donation > date.today():
            st.error("Last donation date cannot be in the future.")
        else:
            payload = {
                "full_name": full_name.strip(),
                "age": int(age),
                "gender": None if gender == "Prefer not to say" else gender,
                "blood_group": blood_group,
                "city": city.strip(),
                "area": area.strip() or None,
                "phone": normalize_phone(phone),
                "last_donation_date": last_donation.isoformat() if last_donation else None,
                "availability_status": availability,
                "share_contact": bool(share_contact),
                "consent": True,
            }
            try:
                existing = (
                    db().table("donors").select("id")
                    .eq("phone", payload["phone"]).execute().data or []
                )
                if existing:
                    st.warning("A donor record with this phone number already exists. Please contact the administrator to update it.")
                else:
                    insert_row("donors", payload)
                    st.success("Thank you! Your donor registration has been submitted.")
                    st.info("Donor eligibility and donation timing must be assessed by qualified medical staff.")
            except Exception as exc:
                show_db_error(exc)


def find_donors_page():
    page_header("Find blood donors", "Search registered donors by blood group and location.")
    col1, col2, col3 = st.columns([1, 1, 1])
    with col1:
        group_filter = st.selectbox("Blood group", ["All blood groups"] + BLOOD_GROUPS)
    with col2:
        city_filter = st.text_input("City", placeholder="e.g. Multan")
    with col3:
        area_filter = st.text_input("Area", placeholder="Optional area")
    try:
        query = db().table("donors").select(
            "id,full_name,blood_group,city,area,phone,last_donation_date,availability_status,share_contact"
        ).eq("availability_status", "Available").eq("share_contact", True)
        if group_filter != "All blood groups":
            query = query.eq("blood_group", group_filter)
        if city_filter.strip():
            query = query.ilike("city", f"%{city_filter.strip()}%")
        if area_filter.strip():
            query = query.ilike("area", f"%{area_filter.strip()}%")
        results = query.limit(100).execute().data or []
        st.caption(f"{len(results)} matching donor(s). Only donors who consented to contact sharing are shown.")
        if results:
            cols = st.columns(2)
            for index, donor in enumerate(results):
                with cols[index % 2]:
                    donor_card(donor)
        else:
            st.info("No matching available donors found. Try another city or blood group, or contact a hospital blood bank.")
    except Exception as exc:
        show_db_error(exc)


def blood_requests_page():
    page_header("Blood requests", "Submit a request or review open community requests.")
    with st.expander("➕ Submit a blood request", expanded=True):
        with st.form("blood_request_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                patient_name = st.text_input("Patient name *", max_chars=100)
                required_group = st.selectbox("Required blood group *", BLOOD_GROUPS)
                units = st.number_input("Units required *", min_value=1, max_value=20, value=1)
                hospital = st.text_input("Hospital name *", max_chars=150)
                city = st.text_input("City *", max_chars=80)
            with col2:
                contact = st.text_input("Contact number *", placeholder="+923001234567")
                required_date = st.date_input("Required date *", min_value=date.today(), value=date.today())
                urgency = st.selectbox("Urgency level", URGENCY_LEVELS)
                details = st.text_area("Additional details (do not include sensitive medical records)", max_chars=500)
            request_consent = st.checkbox("I confirm that this request is genuine and consent to its review by the platform administrator.")
            request_submit = st.form_submit_button("Submit blood request", use_container_width=True)
        if request_submit:
            if not patient_name.strip() or not hospital.strip() or not city.strip() or not contact.strip():
                st.error("Please complete all required fields.")
            elif not valid_phone(contact):
                st.error("Enter a valid contact number with country code.")
            elif not request_consent:
                st.error("Please confirm the request.")
            else:
                request_payload = {
                    "patient_name": patient_name.strip(),
                    "blood_group": required_group,
                    "units": int(units),
                    "hospital_name": hospital.strip(),
                    "city": city.strip(),
                    "contact_number": normalize_phone(contact),
                    "required_date": required_date.isoformat(),
                    "urgency": urgency,
                    "details": details.strip() or None,
                    "status": "Pending",
                    "consent": True,
                }
                try:
                    insert_row("blood_requests", request_payload)
                    st.success("Your blood request has been submitted for review.")
                except Exception as exc:
                    show_db_error(exc)

    st.markdown("### Community requests")
    try:
        requests = (
            db().table("blood_requests")
            .select("id,blood_group,units,hospital_name,city,required_date,urgency,status,created_at")
            .in_("status", ["Pending", "In Progress"])
            .order("created_at", desc=True)
            .limit(100).execute().data or []
        )
        if not requests:
            st.info("There are currently no open blood requests.")
        else:
            for request in requests:
                urgency = request.get("urgency", "Normal")
                st.markdown(
                    f"""
                    <div class="request-card">
                      <div class="request-card-head">
                        <span class="blood-badge">{safe_text(request.get('blood_group'))}</span>
                        <span class="urgency-{safe_text(urgency.lower())}">{safe_text(urgency)}</span>
                      </div>
                      <strong>{safe_text(request.get('hospital_name'))}</strong>
                      <div class="donor-location">📍 {safe_text(request.get('city'))}</div>
                      <div class="request-meta">{safe_text(request.get('units'))} unit(s) · Required: {safe_text(format_date(request.get('required_date')))} · {safe_text(request.get('status'))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            st.caption("Requester contact details are not displayed publicly. Contact the platform administrator for verified follow-up.")
    except Exception as exc:
        show_db_error(exc)


def ai_assistant_page():
    page_header("BloodConnect AI Assistant", "Ask general questions about blood donation in English or Roman Urdu.")
    st.info("This assistant provides general educational information only. It cannot assess personal donor eligibility or replace medical advice.")
    if "ai_messages" not in st.session_state:
        st.session_state.ai_messages = [
            {"role": "assistant", "content": "Assalam-o-Alaikum! Ask me a general question about blood donation. / Blood donation ke bare mein sawal pooch sakte hain."}
        ]
    for message in st.session_state.ai_messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input("Ask about blood donation / Roman Urdu mein sawal likhein...")
    if prompt:
        st.session_state.ai_messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        client = get_groq_client()
        if not client:
            answer = "AI Assistant is not configured yet. Please add GROQ_API_KEY in Streamlit secrets."
            st.session_state.ai_messages.append({"role": "assistant", "content": answer})
            with st.chat_message("assistant"):
                st.warning(answer)
        else:
            with st.chat_message("assistant"):
                with st.spinner("Preparing an answer..."):
                    try:
                        history = [
                            {
                                "role": item["role"],
                                "content": item["content"],
                            }
                            for item in st.session_state.ai_messages[-8:]
                        ]
                        response = client.chat.completions.create(
                            model=get_setting("groq", "model") or get_setting("", "GROQ_MODEL", "llama-3.3-70b-versatile"),
                            messages=[
                                {
                                    "role": "system",
                                    "content": (
                                        "You are BloodConnect's general blood donation education assistant. "
                                        "Reply in the language used by the user, including Roman Urdu when appropriate. "
                                        "Give cautious, general educational information. Never diagnose, prescribe, "
                                        "decide personal donor eligibility, guarantee blood compatibility, or replace "
                                        "medical professionals. Direct urgent cases to a hospital blood bank or emergency "
                                        "services. Explain that blood matching and eligibility require professional testing."
                                    ),
                                },
                                *history,
                            ],
                            temperature=0.4,
                            max_tokens=700,
                        )
                        answer = response.choices[0].message.content or "Sorry, I could not generate an answer."
                        st.markdown(answer)
                        st.session_state.ai_messages.append({"role": "assistant", "content": answer})
                    except Exception as exc:
                        st.error("The AI service is temporarily unavailable. Please try again later.")
                        with st.expander("Technical details"):
                            st.code(str(exc))


# -------------------------- Admin --------------------------

def verify_admin_password(password: str) -> bool:
    expected_hash = get_setting("admin", "password_hash") or get_setting("", "ADMIN_PASSWORD_HASH")
    plain_password = get_setting("admin", "password") or get_setting("", "ADMIN_PASSWORD")
    if expected_hash:
        # Format: pbkdf2_sha256$iterations$salt_hex$digest_hex
        try:
            algorithm, iterations, salt_hex, digest_hex = expected_hash.split("$", 3)
            if algorithm != "pbkdf2_sha256":
                return False
            actual = hashlib.pbkdf2_hmac(
                "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
            ).hex()
            return hmac.compare_digest(actual, digest_hex)
        except Exception:
            return False
    if plain_password:
        return hmac.compare_digest(password, str(plain_password))
    return False


def admin_login_page():
    page_header("Administrator access", "Authorized staff can manage donor records and blood requests.")
    if not st.session_state.get("admin_authenticated"):
        with st.form("admin_login_form"):
            username = st.text_input("Admin username")
            password = st.text_input("Admin password", type="password")
            login = st.form_submit_button("Sign in", use_container_width=True)
        if login:
            expected_username = get_setting("admin", "username") or get_setting("", "ADMIN_USERNAME", "admin")
            if hmac.compare_digest(username, str(expected_username)) and verify_admin_password(password):
                st.session_state.admin_authenticated = True
                st.success("Login successful.")
                st.rerun()
            else:
                st.error("Invalid username or password.")
        st.caption("Admin credentials must be configured in Streamlit secrets. Do not use default credentials in production.")
        return

    st.success("Administrator session active.")
    if st.button("Sign out"):
        st.session_state.admin_authenticated = False
        st.rerun()

    tab_donors, tab_requests = st.tabs(["Manage donors", "Manage blood requests"])
    with tab_donors:
        st.subheader("Donor records")
        try:
            donors = fetch_rows("donors")
            if donors:
                df = pd.DataFrame(donors)
                st.dataframe(df.drop(columns=["phone"], errors="ignore"), use_container_width=True, hide_index=True)
                donor_ids = {f"{d.get('full_name')} · {d.get('blood_group')} · {d.get('city')} · {d.get('id')}": d.get("id") for d in donors}
                selected_label = st.selectbox("Select donor to update or delete", list(donor_ids))
                selected_id = donor_ids[selected_label]
                selected = next(d for d in donors if d.get("id") == selected_id)
                with st.form("admin_edit_donor"):
                    new_status = st.selectbox(
                        "Availability",
                        ["Available", "Unavailable"],
                        index=0 if selected.get("availability_status") == "Available" else 1,
                    )
                    new_share = st.checkbox("Allow contact sharing", value=bool(selected.get("share_contact")))
                    save_donor = st.form_submit_button("Save donor changes")
                if save_donor:
                    update_row("donors", selected_id, {
                        "availability_status": new_status,
                        "share_contact": new_share,
                    })
                    st.success("Donor record updated.")
                    st.rerun()
                if st.button("Delete selected donor", type="secondary"):
                    delete_row("donors", selected_id)
                    st.success("Donor record deleted.")
                    st.rerun()
            else:
                st.info("No donor records found.")
        except Exception as exc:
            show_db_error(exc)

    with tab_requests:
        st.subheader("Blood request records")
        try:
            requests = fetch_rows("blood_requests")
            if requests:
                st.dataframe(pd.DataFrame(requests).drop(columns=["contact_number"], errors="ignore"),
                             use_container_width=True, hide_index=True)
                request_ids = {
                    f"{r.get('blood_group')} · {r.get('hospital_name')} · {r.get('city')} · {r.get('id')}": r.get("id")
                    for r in requests
                }
                selected_label = st.selectbox("Select request", list(request_ids), key="admin_request_select")
                selected_id = request_ids[selected_label]
                selected = next(r for r in requests if r.get("id") == selected_id)
                with st.form("admin_update_request"):
                    new_status = st.selectbox(
                        "Request status",
                        REQUEST_STATUSES,
                        index=REQUEST_STATUSES.index(selected.get("status", "Pending"))
                        if selected.get("status", "Pending") in REQUEST_STATUSES else 0,
                    )
                    save_request = st.form_submit_button("Update request status")
                if save_request:
                    update_row("blood_requests", selected_id, {"status": new_status})
                    st.success("Request status updated.")
                    st.rerun()
            else:
                st.info("No blood requests found.")
        except Exception as exc:
            show_db_error(exc)


# -------------------------- Main --------------------------

def main():
    with st.sidebar:
        st.markdown(
            """
            <div class="brand-block">
              <div class="brand-icon">🩸</div>
              <div><div class="brand-title">BloodConnect</div><div class="brand-subtitle">Donate blood. Share hope.</div></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown("---")
        page = st.radio("MAIN MENU", NAV_ITEMS, label_visibility="visible")
        st.markdown("---")
        st.markdown(
            '<div class="sidebar-note">Every donation matters.<br><strong>Be someone’s hope.</strong></div>',
            unsafe_allow_html=True,
        )
        st.caption("BloodConnect · Community initiative")

    try:
        if page == "Dashboard":
            dashboard_page()
        elif page == "Register as Donor":
            register_donor_page()
        elif page == "Find Donors":
            find_donors_page()
        elif page == "Blood Requests":
            blood_requests_page()
        elif page == "AI Assistant":
            ai_assistant_page()
        elif page == "Admin Login":
            admin_login_page()
    except Exception as exc:
        show_db_error(exc)


if __name__ == "__main__":
    main()

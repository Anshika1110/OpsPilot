import os
import httpx
import pandas as pd
import streamlit as st

API = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")
st.set_page_config(page_title="OpsPilot", page_icon="🧭", layout="wide")
st.title("🧭 OpsPilot")
st.caption("AI-powered support operations · Human-reviewed workflows")
st.info("Internal prototype: responses are reviewed here but no customer messages or financial transactions are sent.")

def request(method, path, **kwargs):
    try:
        headers = dict(kwargs.pop("headers", {}))
        if st.session_state.get("access_token"):
            headers["Authorization"] = f"Bearer {st.session_state['access_token']}"
        response = httpx.request(method, f"{API}{path}", timeout=20, headers=headers, **kwargs)
        if response.status_code == 401 and st.session_state.get("access_token"):
            st.session_state.pop("access_token", None)
            st.session_state["login_notice"] = "Your session ended. Please sign in again."
            st.rerun()
        response.raise_for_status()
        if response.status_code == 204:
            return True
        return response.json()
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.json().get("detail", "Request failed")
        except ValueError:
            detail = "Request failed"
        if not isinstance(detail, str):
            detail = "Check the entered values and try again."
        st.error(f"Request failed: {detail}")
    except httpx.RequestError:
        st.error("Cannot connect to the OpsPilot API. Check that the backend is running.")
    return None

if not st.session_state.get("access_token"):
    st.header("Sign in")
    if st.session_state.get("login_notice"):
        st.info(st.session_state.pop("login_notice"))
    with st.form("login", clear_on_submit=True):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        result = request("POST", "/auth/login", json={"username": username, "password": password})
        if result:
            st.session_state["access_token"] = result["access_token"]
            st.rerun()
    st.stop()

user = request("GET", "/auth/me")
if not user:
    st.stop()

st.sidebar.write(f"Signed in as **{user['username']}** ({user['role']})")
if st.sidebar.button("Sign out"):
    request("POST", "/auth/logout")
    st.session_state.pop("access_token", None)
    st.rerun()

if user["must_change_password"]:
    st.header("Change your temporary password")
    with st.form("change-password", clear_on_submit=True):
        current_password = st.text_input("Current password", type="password")
        new_password = st.text_input("New password (at least 12 characters)", type="password")
        confirm_password = st.text_input("Confirm new password", type="password")
        change = st.form_submit_button("Change password", type="primary")
    if change:
        if new_password != confirm_password:
            st.error("The new passwords do not match.")
        elif request("POST", "/auth/change-password", json={"current_password": current_password, "new_password": new_password}):
            st.session_state.pop("access_token", None)
            st.session_state["login_notice"] = "Password changed. Sign in with your new password."
            st.rerun()
    st.stop()

can_write = user["role"] in ("agent", "admin")
pages = ["Overview", "Ticket management", "Analytics"]
if can_write:
    pages.insert(1, "Create ticket")
if user["role"] == "admin":
    pages.append("Administration")
page = st.sidebar.radio("Workspace", pages)
if page == "Administration":
    st.header("User administration")
    st.caption("Only administrators can create or disable accounts. New users must change their temporary password.")
    with st.form("create-user", clear_on_submit=True):
        new_username = st.text_input("New username")
        new_role = st.selectbox("Role", ["viewer", "agent", "admin"])
        temporary_password = st.text_input("Temporary password (at least 12 characters)", type="password")
        create_user = st.form_submit_button("Create user")
    if create_user and request("POST", "/admin/users", json={"username": new_username, "password": temporary_password, "role": new_role}):
        st.success("User created. Share the temporary password through a secure channel.")
    users = request("GET", "/admin/users")
    if users is not None:
        st.dataframe(pd.DataFrame(users)[["username", "role", "active", "must_change_password"]], hide_index=True)
        eligible = {u["username"]: u["id"] for u in users if u["active"] and u["id"] != user["id"]}
        if eligible:
            selected_user = st.selectbox("Disable a user", list(eligible))
            if st.button("Disable selected user") and request("POST", f"/admin/users/{eligible[selected_user]}/disable"):
                st.rerun()
elif page == "Create ticket":
    st.header("Create a support ticket")
    with st.form("create"):
        name = st.text_input("Customer name")
        email = st.text_input("Customer email")
        subject = st.text_input("Subject")
        description = st.text_area("Describe the issue")
        submitted = st.form_submit_button("Analyze and create ticket", type="primary")
    if submitted:
        with st.spinner("Analyzing request..."):
            result = request("POST", "/tickets", json={"customer_name": name, "customer_email": email, "subject": subject, "description": description})
        if result:
            st.success(f"Ticket created: {result['id']}")
            st.write(f"{result['category']} · {result['priority']} · {result['department']} · {result['intelligence_mode']}")

elif page == "Ticket management":
    st.header("Ticket management")
    search = st.text_input("Search by customer, subject or issue")
    col1, col2, col3, col4 = st.columns(4)
    status = col1.selectbox("Status", ["All", "Open", "In Review", "Approved", "Resolved"])
    priority = col2.selectbox("Priority", ["All", "Critical", "High", "Medium", "Low"])
    department = col3.selectbox("Department", ["All", "Finance", "Technical Support", "Logistics", "Returns", "Customer Success"])
    category = col4.selectbox("Category", ["All", "Billing", "Technical", "Delivery", "Returns", "Account", "General"])
    filters = {k: v for k, v in {"q": search, "status": status if status != "All" else "", "priority": priority if priority != "All" else "", "department": department if department != "All" else "", "category": category if category != "All" else ""}.items() if v}
    tickets = request("GET", "/tickets", params=filters)
    if tickets:
        options = {f"{t['subject']} · {t['customer_name']} · {t['id'][:8]}": t for t in tickets}
        selected = st.selectbox("Select a ticket", list(options))
        ticket = options[selected]
        st.subheader(ticket["subject"])
        st.write(f"**Customer:** {ticket['customer_name']} · {ticket['customer_email']}")
        st.write(f"**Status:** {ticket['status']} · **Priority:** {ticket['priority']} · **Department:** {ticket['department']}")
        st.write(f"**Intelligence:** {ticket['intelligence_mode']} · **Category:** {ticket['category']} · **Sentiment:** {ticket['sentiment']}")
        st.markdown("**Customer request**")
        st.write(ticket["description"])
        st.markdown("**Recommended action**")
        st.write(ticket["recommendation"])
        with st.form(f"draft-{ticket['id']}"):
            draft = st.text_area("Response draft", value=ticket["response_draft"], height=150, disabled=not can_write or ticket["status"] == "Resolved")
            save = st.form_submit_button("Save draft", disabled=not can_write or ticket["status"] == "Resolved")
            approve = st.form_submit_button("Approve current draft", disabled=not can_write or ticket["status"] in ("Approved", "Resolved"))
        if save and request("PUT", f"/tickets/{ticket['id']}/draft", json={"response_draft": draft}):
            st.rerun()
        if approve and request("POST", f"/tickets/{ticket['id']}/approve", json={"response_draft": draft}):
            st.rerun()
        b, c, d = st.columns(3)
        if b.button("Reject draft", disabled=not can_write or ticket["status"] == "Resolved") and request("POST", f"/tickets/{ticket['id']}/reject"):
            st.rerun()
        if c.button("Resolve ticket", disabled=not can_write or ticket["status"] != "Approved") and request("POST", f"/tickets/{ticket['id']}/resolve"):
            st.rerun()
        if d.button("Regenerate draft", disabled=not can_write or ticket["status"] == "Resolved"):
            with st.spinner("Generating a new draft..."):
                if request("POST", f"/tickets/{ticket['id']}/regenerate"):
                    st.rerun()
        st.subheader("Activity")
        for activity in reversed(ticket["activities"]):
            st.write(f"**{activity['action']}** — {activity['detail']} · {activity['created_at']}")
    elif tickets == []:
        st.info("No tickets found. Create one to get started.")

else:
    stats = request("GET", "/analytics/summary")
    if stats:
        cols = st.columns(4)
        for col, label, value in zip(cols, ["Total", "Open", "Resolved", "Resolution rate"], [stats["total"], stats["open"], stats["resolved"], f"{stats['resolution_rate']}%"]):
            col.metric(label, value)
        if page == "Overview":
            st.subheader("Recent tickets")
            tickets = request("GET", "/tickets")
            if tickets:
                st.dataframe(pd.DataFrame(tickets)[["subject", "customer_name", "priority", "department", "status", "intelligence_mode"]].head(10), hide_index=True, use_container_width=True)
            else:
                st.info("Create a ticket to see activity here.")
        else:
            st.subheader("Resolution trend")
            if stats["resolution_trend"]:
                st.line_chart(pd.DataFrame(stats["resolution_trend"]).set_index("date"))
            else:
                st.caption("No resolved tickets yet.")
            for title, key in [("Categories", "categories"), ("Sentiment", "sentiments"), ("Department workload", "departments"), ("Priorities", "priorities")]:
                st.subheader(title)
                if stats[key]:
                    st.bar_chart(pd.DataFrame(stats[key]).set_index("name"))
                else:
                    st.caption("No data yet.")

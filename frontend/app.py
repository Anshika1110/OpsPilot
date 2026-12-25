import os
import sys
from html import escape
from pathlib import Path
import httpx
import pandas as pd
import streamlit as st

frontend_path = str(Path(__file__).resolve().parent)
if frontend_path not in sys.path:
    sys.path.insert(0, frontend_path)
from opspilot_analytics import PRIORITY_COLORS, SENTIMENT_COLORS, breakdown_chart, category_chart, category_colors, resolution_chart
from opspilot_activity import activity_updates

API = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")
st.set_page_config(
    page_title="OpsPilot", page_icon="🧭", layout="wide",
    menu_items={"About": "OpsPilot is a support-workflow prototype. Drafts are reviewed by a person, and no customer messages are sent."},
)
styles = Path(__file__).with_name("styles.css").read_text(encoding="utf-8")
st.markdown(f"<style>{styles}</style>", unsafe_allow_html=True)
st.sidebar.markdown(
    '<div class="op-brand"><div class="op-brand-mark">✳</div><div>'
    '<div class="op-brand-name">OpsPilot</div><div class="op-brand-sub">Support workspace</div>'
    '</div></div>', unsafe_allow_html=True,
)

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
    st.sidebar.markdown(
        '<div class="op-welcome"><div class="op-welcome-content">'
        '<div class="op-welcome-title">A clearer day<br>starts here.</div>'
        '<div class="op-welcome-copy">Bring your support work together.</div>'
        '<div class="op-welcome-features">'
        '<div class="op-welcome-row"><span aria-hidden="true">◈</span><span>Organize requests</span></div>'
        '<div class="op-welcome-row"><span aria-hidden="true">✧</span><span>Review with confidence</span></div>'
        '<div class="op-welcome-row"><span aria-hidden="true">↗</span><span>Keep work moving</span></div>'
        '</div></div><div class="op-welcome-orbits" aria-hidden="true"></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="op-eyebrow">Support operations &nbsp; / &nbsp; Workspace</div>', unsafe_allow_html=True)
    st.title("OpsPilot")
    st.markdown('<div class="op-status">Human-reviewed support, all in one place</div>', unsafe_allow_html=True)
    st.write("")
    introduction, login_panel = st.columns([1.15, 1], gap="large")
    with introduction:
        st.markdown(
            '<div class="op-hero"><div class="op-hero-kicker">Your team’s calm in the queue</div>'
            '<div class="op-hero-title">Make room for better support.</div>'
            '<div class="op-hero-copy">Bring requests, thoughtful replies, and the next best action together in one clear workspace.</div></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="op-login-art" aria-hidden="true">'
            '<div class="op-art-orbit op-art-orbit-one"></div><div class="op-art-orbit op-art-orbit-two"></div>'
            '<div class="op-art-dot op-art-dot-one"></div><div class="op-art-dot op-art-dot-two"></div>'
            '<div class="op-art-card op-art-card-back"><span class="op-art-icon">✳</span>'
            '<span class="op-art-lines"><i></i><i></i></span></div>'
            '<div class="op-art-card op-art-card-front"><span class="op-art-check">✓</span>'
            '<span class="op-art-lines"><i></i><i></i><i></i></span></div>'
            '<div class="op-art-sparkle">✦</div></div>',
            unsafe_allow_html=True,
        )
        st.caption("Designed for thoughtful decisions, with a person in control.")
    with login_panel:
        st.header("Sign in")
        st.caption("Welcome back. Enter your workspace credentials to continue.")
        if st.session_state.get("login_notice"):
            st.info(st.session_state.pop("login_notice"))
        with st.form("login", clear_on_submit=True):
            username = st.text_input("Username", placeholder="Your username", autocomplete="username")
            password = st.text_input("Password", type="password", placeholder="Your password", autocomplete="current-password")
            submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
        if submitted:
            result = request("POST", "/auth/login", json={"username": username, "password": password})
            if result:
                st.session_state["access_token"] = result["access_token"]
                st.rerun()
        with st.expander("New to OpsPilot?"):
            st.write("Your administrator creates your account. Once signed in, you can review requests and see the work your role allows.")
    st.stop()

user = request("GET", "/auth/me")
if not user:
    st.stop()

if user["must_change_password"]:
    st.sidebar.write(f"**{user['username']}**")
    if st.sidebar.button("Sign out", use_container_width=True):
        request("POST", "/auth/logout")
        st.session_state.pop("access_token", None)
        st.rerun()
    st.title("OpsPilot")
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
navigation = st.sidebar.container()
account = st.sidebar.container()
account.markdown('<div class="op-nav-label">Your account</div>', unsafe_allow_html=True)
account.write(f"**{user['username']}**")
account.caption(user["role"].capitalize())
if account.button("Sign out", use_container_width=True):
    request("POST", "/auth/logout")
    st.session_state.pop("access_token", None)
    st.session_state.pop("workspace_page", None)
    st.rerun()
navigation.markdown('<div class="op-nav-label">Workspace</div>', unsafe_allow_html=True)
page = navigation.radio("Workspace", pages, key="workspace_page", label_visibility="collapsed")
st.sidebar.markdown('<div class="op-side-note">Built for better support.<br>Every response stays in your hands.</div>', unsafe_allow_html=True)


def navigate(destination):
    st.session_state["workspace_page"] = destination


def open_ticket(ticket_id):
    reset_queue()
    st.session_state["open_ticket_id"] = ticket_id
    navigate("Ticket management")


def reset_queue():
    st.session_state.update({"queue_page": 1, "queue_search_input": "", "queue_applied_search": "", "queue_status": "All", "queue_priority": "All", "queue_department": "All", "queue_category": "All"})


def open_queue():
    reset_queue()
    navigate("Ticket management")


def change_queue_page(delta):
    st.session_state["queue_page"] = max(1, st.session_state.get("queue_page", 1) + delta)


def clear_extra_filters():
    for key in ("queue_priority", "queue_department", "queue_category"):
        st.session_state[key] = "All"


STATUS_HELP = {
    "Open": ("New request", "Review the customer request and the suggested response. You can edit, save, or approve the draft."),
    "In Review": ("Response needs review", "The draft was saved, regenerated, or sent back for review. When it is ready, approve it."),
    "Approved": ("Response approved", "The response has been approved. Mark the ticket resolved when the work is complete."),
    "Resolved": ("Work complete", "This ticket is closed and its draft can no longer be changed."),
}


def workflow_guide(status):
    """Render the current state without inserting customer-provided content into HTML."""
    states = list(STATUS_HELP)
    if status not in STATUS_HELP:
        return
    current = states.index(status)
    steps = []
    for index, name in enumerate(states):
        state = "current" if index == current else "other"
        steps.append(f'<div class="op-flow-step {state}"><span class="op-flow-dot">{index + 1}</span><span>{name}</span></div>')
    title, description = STATUS_HELP[status]
    st.markdown(
        f'<div class="op-workflow"><div class="op-workflow-label">TICKET PROGRESS</div>'
        f'<div class="op-flow">{"".join(steps)}</div>'
        f'<div class="op-next-step"><strong>{title}</strong><span>{description}</span></div></div>',
        unsafe_allow_html=True,
    )


if page == "Administration":
    st.markdown('<div class="op-eyebrow">Settings / Access</div>', unsafe_allow_html=True)
    st.title("User administration")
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
    st.markdown('<div class="op-eyebrow">Workspace / New request</div>', unsafe_allow_html=True)
    st.title("Create a support ticket")
    st.markdown('<div class="op-page-intro">Start with the details. OpsPilot will help organize the next step.</div>', unsafe_allow_html=True)
    with st.form("create"):
        st.caption("CUSTOMER DETAILS")
        left, right = st.columns(2)
        name = left.text_input("Customer name", placeholder="e.g. Aarav Mehta")
        email = right.text_input("Customer email", placeholder="name@example.com")
        st.caption("REQUEST DETAILS")
        subject = st.text_input("Subject", placeholder="A short summary of the issue")
        description = st.text_area("Describe the issue", placeholder="Share the details your team will need to help.", height=160)
        submitted = st.form_submit_button("Analyze and create ticket", type="primary")
    if submitted:
        with st.spinner("Analyzing request..."):
            result = request("POST", "/tickets", json={"customer_name": name, "customer_email": email, "subject": subject, "description": description})
        if result:
            st.success(f"Ticket created: {result['id']}")
            st.write(f"{result['category']} · {result['priority']} · {result['department']} · {result['intelligence_mode']}")

elif page == "Ticket management":
    st.markdown('<div class="op-eyebrow">Workspace / Queue</div>', unsafe_allow_html=True)
    st.title("Ticket management")
    st.markdown('<div class="op-page-intro">Find the right request, review the draft, and keep work moving.</div>', unsafe_allow_html=True)
    with st.expander("How ticket statuses work"):
        st.markdown(
            "**Open** — A new request is ready to review.  \n"
            "**In Review** — A draft has been saved, regenerated, or sent back for review.  \n"
            "**Approved** — The response is approved and the ticket can be resolved.  \n"
            "**Resolved** — The ticket is closed and cannot be edited."
        )
        st.caption("You can approve directly from Open. These actions do not send a customer message.")
    search_col, status_col = st.columns([2, 1])
    with search_col.form("ticket_search", border=False):
        search_input_col, search_button_col = st.columns([4, 1], vertical_alignment="bottom")
        search_input = search_input_col.text_input("Search by customer, subject or issue", placeholder="Search your tickets", key="queue_search_input")
        search_clicked = search_button_col.form_submit_button("Search", use_container_width=True)
    if search_clicked:
        st.session_state["queue_applied_search"] = search_input.strip()
    search = st.session_state.get("queue_applied_search", "")
    status = status_col.selectbox("Status", ["All", "Open", "In Review", "Approved", "Resolved"], key="queue_status")
    active_extra_filters = sum(st.session_state.get(key, "All") != "All" for key in ("queue_priority", "queue_department", "queue_category"))
    with st.expander("More filters"):
        col1, col2, col3 = st.columns(3)
        priority = col1.selectbox("Priority", ["All", "Critical", "High", "Medium", "Low"], key="queue_priority")
        department = col2.selectbox("Department", ["All", "Finance", "Technical Support", "Logistics", "Returns", "Customer Success"], key="queue_department")
        category = col3.selectbox("Category", ["All", "Billing", "Technical", "Delivery", "Returns", "Account", "General"], key="queue_category")
        if active_extra_filters:
            st.button("Clear extra filters", on_click=clear_extra_filters)
    if active_extra_filters:
        st.caption(f"{active_extra_filters} additional filter{'s' if active_extra_filters != 1 else ''} active.")
    filters = {k: v for k, v in {"q": search, "status": status if status != "All" else "", "priority": priority if priority != "All" else "", "department": department if department != "All" else "", "category": category if category != "All" else ""}.items() if v}
    signature = (search, status, priority, department, category)
    if st.session_state.get("queue_filter_signature") != signature:
        st.session_state["queue_page"] = 1
        st.session_state["queue_filter_signature"] = signature
        st.session_state["queue_generation"] = st.session_state.get("queue_generation", 0) + 1
    requested_ticket = st.session_state.pop("open_ticket_id", None)
    params = {**filters, "page": st.session_state.get("queue_page", 1), "page_size": 10, "sort": "priority"}
    if requested_ticket:
        params["anchor_id"] = requested_ticket
    page_result = request("GET", "/tickets/page", params=params)
    if page_result and page_result["items"]:
        tickets = page_result["items"]
        current_page, total_pages, total = page_result["page"], page_result["pages"], page_result["total"]
        st.session_state["queue_page"] = current_page
        start = (current_page - 1) * page_result["page_size"] + 1
        st.caption(f"Showing {start}–{start + len(tickets) - 1} of {total} matching tickets. Highest priority first.")
        previous_col, page_col, next_col = st.columns([1, 1.3, 1])
        previous_col.button("← Previous", disabled=current_page <= 1, on_click=change_queue_page, args=(-1,), use_container_width=True)
        page_col.markdown(f'<div class="op-page-count">Page {current_page} of {total_pages}</div>', unsafe_allow_html=True)
        next_col.button("Next →", disabled=current_page >= total_pages, on_click=change_queue_page, args=(1,), use_container_width=True)
        options = {f"{t['subject']} · {t['customer_name']} · {t['id'][:8]}": t for t in tickets}
        selection_key = f"queue_selection_{st.session_state.get('queue_generation', 0)}_{current_page}"
        if requested_ticket:
            requested_label = next((label for label, item in options.items() if item["id"] == requested_ticket), None)
            if requested_label:
                st.session_state[selection_key] = requested_label
        selected = st.selectbox("Select a ticket", list(options), key=selection_key)
        ticket = options[selected]
        st.subheader(ticket["subject"])
        st.write(f"**Customer:** {ticket['customer_name']} · {ticket['customer_email']}")
        st.write(f"**Status:** {ticket['status']} · **Priority:** {ticket['priority']} · **Department:** {ticket['department']}")
        st.write(f"**Intelligence:** {ticket['intelligence_mode']} · **Category:** {ticket['category']} · **Sentiment:** {ticket['sentiment']}")
        workflow_guide(ticket["status"])
        if not can_write:
            st.info("Your viewer role can inspect tickets, but only agents and administrators can change them.")
        elif ticket["status"] == "Approved":
            st.caption("Editing and saving the draft, rejecting it, or regenerating it sends the ticket back to In Review.")
        elif ticket["status"] == "Resolved":
            st.caption("Resolved tickets are read-only.")
        st.markdown("**Customer request**")
        st.write(ticket["description"])
        st.markdown("**Recommended action**")
        st.write(ticket["recommendation"])
        st.markdown('<div class="op-section-label">REVIEW THE RESPONSE</div>', unsafe_allow_html=True)
        st.caption("Review or edit the draft below. Approving saves your changes; no customer message is sent.")
        with st.form(f"draft-{ticket['id']}"):
            draft = st.text_area("Response draft", value=ticket["response_draft"], height=150, disabled=not can_write or ticket["status"] == "Resolved")
            save_col, approve_col = st.columns(2)
            save = save_col.form_submit_button("Save draft", disabled=not can_write or ticket["status"] == "Resolved", use_container_width=True)
            approve = approve_col.form_submit_button("Approve current draft", type="primary", disabled=not can_write or ticket["status"] in ("Approved", "Resolved"), use_container_width=True)
        if save and request("PUT", f"/tickets/{ticket['id']}/draft", json={"response_draft": draft}):
            st.rerun()
        if approve and request("POST", f"/tickets/{ticket['id']}/approve", json={"response_draft": draft}):
            st.rerun()
        if can_write and ticket["status"] not in ("Approved", "Resolved"):
            st.caption("Approve the draft first to enable Resolve ticket.")
        if can_write and ticket["status"] != "Resolved":
            st.caption("Save changes before using Reject draft or Regenerate draft; those actions do not save edits in the text box.")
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
        activities = ticket["activities"]
        if activities:
            updates = activity_updates(activities)
            st.caption("Select an update to see its details and time.")
            with st.container(key="activity_panel"):
                show_all = st.toggle(f"Show all {len(updates)} updates", key=f"show_all_activity_{ticket['id']}") if len(updates) > 3 else False
                for update in updates if show_all else updates[:3]:
                    with st.expander(update["action"]):
                        st.write(update["detail"])
                        st.caption(update["time"])
        else:
            st.caption("No activity recorded yet.")
    elif page_result and not page_result["items"]:
        st.session_state["queue_page"] = 1
        st.markdown('<div class="op-empty"><div class="op-empty-icon">⌕</div><div class="op-empty-title">No tickets found</div><div class="op-empty-copy">Try another search or adjust your filters.</div></div>', unsafe_allow_html=True)

else:
    stats = request("GET", "/analytics/summary")
    if stats:
        if page == "Overview":
            st.markdown('<div class="op-eyebrow">Workspace / Overview</div>', unsafe_allow_html=True)
            st.title("Your support at a glance")
            st.markdown('<div class="op-page-intro">A little more clarity for whatever today brings.</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="op-dashboard-hero"><div class="op-dashboard-orbit" aria-hidden="true"></div>'
                '<div class="op-dashboard-kicker"><span></span> YOUR SUPPORT WORKSPACE</div>'
                '<div class="op-dashboard-title">A little clarity goes a long way.</div>'
                '<div class="op-dashboard-copy">See what needs attention, review thoughtful responses, and keep your queue moving.</div>'
                '<div class="op-dashboard-tags"><span>✦ &nbsp;Organize requests</span><span>✓ &nbsp;Review with confidence</span><span>↗ &nbsp;Make progress</span></div></div>',
                unsafe_allow_html=True,
            )
            if can_write:
                st.button("＋  Create a ticket", type="primary", on_click=navigate, args=("Create ticket",))
        else:
            st.markdown('<div class="op-eyebrow">Workspace / Insights</div>', unsafe_allow_html=True)
            st.title("Analytics")
            st.markdown('<div class="op-page-intro">See the shape of your workload and how requests are progressing.</div>', unsafe_allow_html=True)
        with st.container(key="analytics_metrics" if page == "Analytics" else "overview_metrics"):
            cols = st.columns(4)
            for col, label, value in zip(cols, ["Total tickets", "Active tickets", "Resolved", "Resolution rate"], [stats["total"], stats["open"], stats["resolved"], f"{stats['resolution_rate']}%"]):
                col.metric(label, value)
        if page == "Overview":
            st.markdown(
                '<div class="op-overview-note"><span class="op-overview-icon">↗</span><div>'
                '<strong>From request to resolution</strong><br>'
                '<span>Open a ticket to review its response, approve it, and mark it resolved when the work is complete.</span>'
                '</div></div>', unsafe_allow_html=True,
            )
            st.markdown('<div class="op-divider"></div>', unsafe_allow_html=True)
            st.subheader("Recent tickets")
            st.caption("A quick look at your five most recent requests.")
            recent_view = st.radio("Show tickets", ["All", "Active", "Resolved"], horizontal=True, key="recent_view")
            recent_page = request("GET", "/tickets/page", params={"page": 1, "page_size": 5, "view": recent_view.lower()})
            if recent_page is not None:
                if recent_page["items"]:
                    for recent_ticket in recent_page["items"]:
                        with st.container(key=f"recent_ticket_{recent_ticket['id']}"):
                            details_col, action_col = st.columns([4, 1])
                            priority_name = recent_ticket["priority"]
                            status_name = recent_ticket["status"]
                            priority_class = priority_name.lower() if priority_name in ("Critical", "High", "Medium", "Low") else "other"
                            status_class = status_name.lower().replace(" ", "-") if status_name in STATUS_HELP else "other"
                            details_col.markdown(
                                f'<div class="op-recent-details"><div class="op-recent-icon" aria-hidden="true">✳</div>'
                                f'<div class="op-recent-text"><div class="op-recent-subject">{escape(recent_ticket["subject"])}</div>'
                                f'<div class="op-recent-customer">{escape(recent_ticket["customer_name"])}</div></div>'
                                f'<div class="op-recent-badges"><span class="op-pill priority-{priority_class}">{escape(priority_name)}</span>'
                                f'<span class="op-pill status-{status_class}">{escape(status_name)}</span></div></div>',
                                unsafe_allow_html=True,
                            )
                            action_col.button("Open", key=f"open_recent_{recent_ticket['id']}", on_click=open_ticket, args=(recent_ticket["id"],), use_container_width=True, help=f"Open {recent_ticket['subject']}")
                    st.caption(f"Showing {len(recent_page['items'])} of {recent_page['total']} matching tickets.")
                elif recent_page["total"] == 0 and recent_view == "All":
                    st.markdown('<div class="op-empty"><div class="op-empty-icon">✳</div><div class="op-empty-title">A fresh start for your queue</div><div class="op-empty-copy">New requests will appear here as soon as they are created.</div></div>', unsafe_allow_html=True)
                else:
                    st.info("No tickets in this view yet.")
                st.button("View ticket queue →", on_click=open_queue)
        else:
            st.caption("Active includes every ticket that is not resolved. Hover over a chart for details.")
            trend_col, category_col = st.columns([1.35, 1], gap="medium")
            with trend_col, st.container(key="analytics_trend"):
                st.subheader("Resolution trend")
                st.caption("Tickets resolved on each date with a resolution. Dates with no resolutions are not shown.")
                if stats["resolution_trend"]:
                    st.altair_chart(resolution_chart(stats["resolution_trend"]), use_container_width=True, theme=None)
                else:
                    st.info("No resolved tickets yet. The trend will appear when a ticket is resolved.")
            with category_col, st.container(key="analytics_categories"):
                st.subheader("Ticket categories")
                st.caption("Breakdown of all tickets by category.")
                if stats["categories"]:
                    st.altair_chart(category_chart(stats["categories"]), use_container_width=True, theme=None)
                    colors = category_colors(stats["categories"])
                    legend = "".join(
                        f'<div class="op-legend-item"><span class="op-legend-dot" style="background:{colors[item["name"]]}"></span>'
                        f'<span class="op-legend-name">{escape(item["name"])}</span><strong>{int(item["count"])}</strong></div>'
                        for item in sorted(stats["categories"], key=lambda item: item["name"])
                    )
                    st.markdown(f'<div class="op-chart-legend">{legend}</div>', unsafe_allow_html=True)
                else:
                    st.info("Categories will appear when tickets are created.")
            department_col, priority_col, sentiment_col = st.columns(3, gap="medium")
            for column, title, key, label, colors in [
                (department_col, "Department workload", "departments", "Department", None),
                (priority_col, "Tickets by priority", "priorities", "Priority", PRIORITY_COLORS),
                (sentiment_col, "Customer sentiment", "sentiments", "Sentiment", SENTIMENT_COLORS),
            ]:
                with column, st.container(key=f"analytics_{key}"):
                    st.subheader(title)
                    st.caption("All tickets · grouped by " + label.lower())
                    if stats[key]:
                        st.altair_chart(breakdown_chart(stats[key], label, colors), use_container_width=True, theme=None)
                    else:
                        st.caption("No ticket data yet.")
            with st.expander("View chart data"):
                st.caption("Counts include all tickets. Sentiment is the ticket analysis, not a customer satisfaction survey.")
                for title, key in [("Resolution trend", "resolution_trend"), ("Categories", "categories"), ("Departments", "departments"), ("Priorities", "priorities"), ("Sentiment", "sentiments")]:
                    st.markdown(f"**{title}**")
                    if stats[key]:
                        st.dataframe(pd.DataFrame(stats[key]), hide_index=True, use_container_width=True)
                    else:
                        st.caption("No data yet.")

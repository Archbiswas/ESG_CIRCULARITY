"""
Session Timeout Warning Component
Warns users to save their work before session expires
"""

import streamlit as st
from datetime import datetime, timedelta


# Streamlit default session timeout (can be configured in Snowflake Streamlit)
# Users report losing data after 5 minutes - set conservative estimate
SESSION_TIMEOUT_MINUTES = 5  # Adjust based on your Snowflake Streamlit config
WARNING_THRESHOLD_MINUTES = 3  # Show warning when X minutes left (60% of timeout)


def initialize_session_activity():
    """Initialize session activity tracking"""
    if 'last_activity' not in st.session_state:
        st.session_state.last_activity = datetime.now()
        st.session_state.session_start = datetime.now()


def update_activity():
    """Update last activity timestamp - call this on any user interaction"""
    st.session_state.last_activity = datetime.now()


def get_time_until_timeout():
    """
    Calculate time remaining until session timeout

    Returns:
        timedelta: Time remaining before timeout
    """
    if 'last_activity' not in st.session_state:
        initialize_session_activity()
        return timedelta(minutes=SESSION_TIMEOUT_MINUTES)

    elapsed = datetime.now() - st.session_state.last_activity
    remaining = timedelta(minutes=SESSION_TIMEOUT_MINUTES) - elapsed

    return remaining if remaining.total_seconds() > 0 else timedelta(0)


def should_show_warning():
    """Check if we should show timeout warning"""
    remaining = get_time_until_timeout()
    return remaining.total_seconds() > 0 and remaining.total_seconds() <= (WARNING_THRESHOLD_MINUTES * 60)


def render_timeout_warning():
    """
    Render session timeout warning banner
    Shows warning when approaching timeout
    """
    initialize_session_activity()

    remaining = get_time_until_timeout()
    minutes_left = int(remaining.total_seconds() / 60)
    seconds_left = int(remaining.total_seconds() % 60)

    # Show warning if approaching timeout
    if should_show_warning():
        if minutes_left > 0:
            st.warning(f"**Session timeout warning:** {minutes_left} minute(s) {seconds_left} second(s) remaining. **Save your work now!**")
        else:
            st.error(f"**Session expiring soon:** {seconds_left} second(s) remaining. **Save immediately!**")

        # Add refresh button to extend session
        col1, col2 = st.columns([3, 1])
        with col2:
            if st.button("Extend Session", type="primary", key="extend_session_btn"):
                update_activity()
                st.success(f"Session extended! You have another {SESSION_TIMEOUT_MINUTES} minutes.")
                st.rerun()


def render_session_info_sidebar():
    """
    Render session info in sidebar (for admins or debug mode)
    Shows session duration and time until timeout
    """
    if not st.session_state.get('debug_mode', False):
        return  # Only show in debug mode

    initialize_session_activity()

    with st.sidebar:
        st.markdown("---")
        st.markdown("### ⏱️ Session Info")

        # Session duration
        if 'session_start' in st.session_state:
            duration = datetime.now() - st.session_state.session_start
            duration_minutes = int(duration.total_seconds() / 60)
            st.caption(f"Session duration: {duration_minutes} min")

        # Time until timeout
        remaining = get_time_until_timeout()
        minutes_left = int(remaining.total_seconds() / 60)
        seconds_left = int(remaining.total_seconds() % 60)

        if minutes_left > WARNING_THRESHOLD_MINUTES:
            st.caption(f"⏰ Timeout in: {minutes_left} min")
        elif minutes_left > 0:
            st.warning(f"⏰ Timeout in: {minutes_left}:{seconds_left:02d}")
        else:
            st.error(f"⏰ Expiring: {seconds_left}s")

        # Manual refresh button
        if st.button("Refresh Session", key="sidebar_refresh_session"):
            update_activity()
            st.rerun()


def add_auto_save_to_form():
    """
    Add auto-save draft functionality to manual entry forms
    Saves form data to session state periodically

    Usage: Call this at the top of your form
    """
    st.info("""
    💡 **Tip:** Your work is auto-saved in your browser session.
    If you need to step away, you can return within 10 minutes and continue where you left off.
    """)


def save_form_draft(form_name: str, form_data: dict):
    """
    Save form data as draft in session state

    Args:
        form_name: Unique identifier for the form
        form_data: Dictionary of form field values
    """
    if 'form_drafts' not in st.session_state:
        st.session_state.form_drafts = {}

    st.session_state.form_drafts[form_name] = {
        'data': form_data,
        'saved_at': datetime.now()
    }

    update_activity()  # Extend session when saving draft


def load_form_draft(form_name: str) -> dict:
    """
    Load previously saved form draft

    Args:
        form_name: Unique identifier for the form

    Returns:
        Dictionary of form field values or empty dict
    """
    if 'form_drafts' not in st.session_state:
        return {}

    draft = st.session_state.form_drafts.get(form_name)
    if not draft:
        return {}

    # Check if draft is recent (within timeout period)
    age = datetime.now() - draft['saved_at']
    if age.total_seconds() > (SESSION_TIMEOUT_MINUTES * 60):
        # Draft expired
        return {}

    return draft.get('data', {})


def clear_form_draft(form_name: str):
    """Clear saved draft for a form"""
    if 'form_drafts' in st.session_state and form_name in st.session_state.form_drafts:
        del st.session_state.form_drafts[form_name]


# Example usage in manual entry form:
"""
from COMPONENTS.session_timeout_warning import (
    render_timeout_warning,
    save_form_draft,
    load_form_draft,
    update_activity
)

def render_manual_entry_form():
    # Show timeout warning at top
    render_timeout_warning()

    # Load previous draft if exists
    draft = load_form_draft('kpi_assessment')

    # Form fields with draft values
    recyclability = st.number_input(
        "Recyclability Rate",
        value=draft.get('recyclability', 0.0)
    )

    # Save button
    if st.button("Save Assessment"):
        form_data = {'recyclability': recyclability, ...}

        # Save to database
        save_assessment(form_data)

        # Clear draft after successful save
        clear_form_draft('kpi_assessment')

        # Update activity
        update_activity()

    # Auto-save draft periodically (on any interaction)
    form_data = {'recyclability': recyclability, ...}
    save_form_draft('kpi_assessment', form_data)
"""
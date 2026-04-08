"""
ABB Circularity Assessment Tool - Main Application
Modularized version with improved structure
"""

import streamlit as st
from datetime import datetime

# Initialize logging first
from SERVICES.logging_service import logger, log_user_action

# Import services
from SERVICES import DataService, ExcelService, AssessmentService, ChangeLogService
from config import FIELD_MAPPING

from data_validation import Validator
from config import SYSTEM_ADMINS, get_system_admins_from_db, is_current_user_admin




from TABS import (
    render_data_input_tab,
    render_assessment_tab,
    render_reports_tab,
    render_info_tab,
    render_admin_tab,
    render_validation_tab  # 4-eye principle validation
)

# Import components
from COMPONENTS.sidebar import render_sidebar
from COMPONENTS.session_manager import initialize_session_state


def main():
    """Main application entry point"""

    # Page configuration
    st.set_page_config(
        page_title="ABB Circularity Assessment",
        layout="wide",
        initial_sidebar_state="expanded"
    )

    # Custom CSS to make pills more prominent and widen sidebar
    st.markdown("""
    <style>
    /* Widen the sidebar for better readability - only when expanded */
    section[data-testid="stSidebar"][aria-expanded="true"] {
        width: 28rem !important;
        min-width: 28rem !important;
    }

    section[data-testid="stSidebar"][aria-expanded="true"] > div {
        width: 28rem !important;
        min-width: 28rem !important;
    }

    /* When collapsed, ensure minimal width */
    section[data-testid="stSidebar"][aria-expanded="false"] {
        width: auto !important;
        min-width: auto !important;
    }

    /* Make pills larger and more prominent */
    div[data-testid="stHorizontalBlock"] button[kind="secondary"] {
        font-size: 18px !important;
        font-weight: 600 !important;
        padding: 16px 32px !important;
        border: 2px solid #e0e0e0 !important;
        border-radius: 8px !important;
        margin: 4px !important;
    }

    /* Selected pill styling */
    div[data-testid="stHorizontalBlock"] button[kind="primary"] {
        font-size: 18px !important;
        font-weight: 700 !important;
        padding: 16px 32px !important;
        border-radius: 8px !important;
        margin: 4px !important;
        box-shadow: 0 2px 8px rgba(0,0,0,0.15) !important;
    }

    /* Reduce header sizes to make pills stand out more */
    h1 {
        font-size: 2.2rem !important;
        margin-bottom: 1rem !important;
    }

    h2 {
        font-size: 1.8rem !important;
        margin-top: 1.5rem !important;
        margin-bottom: 0.8rem !important;
    }

    h3 {
        font-size: 1.4rem !important;
        margin-top: 1rem !important;
        margin-bottom: 0.6rem !important;
    }

    h4 {
        font-size: 1.2rem !important;
        margin-top: 0.8rem !important;
        margin-bottom: 0.5rem !important;
    }

    /* Make info boxes less prominent */
    div[data-testid="stNotification"] {
        padding: 0.5rem 1rem !important;
        margin: 0.5rem 0 !important;
    }
    </style>
    """, unsafe_allow_html=True)

    # Initialize session state
    initialize_session_state()

    # Log session start
    if 'session_logged' not in st.session_state:
        logger.log_session_event("START")
        st.session_state.session_logged = True
    
    # Title and intro (collapsed by default to save space)
    st.title("ABB Circularity Assessment Tool")

    st.markdown("""
    This application helps you gather and consolidate all relevant circularity information according to ABB's Circularity Approach.

    💬 **Feedback and Bug Reporting:** Please report any issues or suggestions for improvement to the Circular Economy Team at [Feedback Form](https://abb.sharepoint.com/:l:/t/Sustainabilitydataautomation/FO1pAvS0_EdCjCuT-3V2B4kB74ElIPyOZ0GnM6k-AQJeAg?e=e6bCGQ).
    """)

    st.markdown("---")

    # Render sidebar
    render_sidebar()

    # Get Snowflake session early for admin and validator checks
    try:
        from snowflake.snowpark.context import get_active_session
        session = get_active_session()
    except Exception as e:
        logger.error("Failed to get Snowflake session", exception=e)
        session = None

    # Check if user is admin (database-driven with fallback to config)
    # Cache result in session state to avoid repeated database queries throughout the app
    current_user = st.session_state.get('username', '').lower()
    if 'is_admin' not in st.session_state or st.session_state.get('refresh_admin_status', False):
        if session:
            admins = get_system_admins_from_db(session)
        else:
            admins = [a.lower() for a in SYSTEM_ADMINS]
        st.session_state.is_admin = current_user in admins
        st.session_state.refresh_admin_status = False

    is_admin = st.session_state.is_admin

    # Initialize change_log_service early so validator check works
    if 'change_log_service' not in st.session_state and session:
        from SERVICES.change_log_service import ChangeLogService
        try:
            st.session_state.change_log_service = ChangeLogService(session)
        except Exception as e:
            # If initialization fails, continue without service (admins only as validators)
            pass

    # Initialize reports_service for the new reports functionality
    if 'reports_service' not in st.session_state and session:
        from SERVICES.reports_service import ReportService
        try:
            st.session_state.reports_service = ReportService(session)
        except Exception as e:
            # If initialization fails, reports will show warning message
            pass

    # Check validator status from database
    # Note: is_user_validator() handles its own fallbacks for error cases
    is_validator = False
    if 'change_log_service' in st.session_state:
        is_validator = st.session_state.change_log_service.is_user_validator(current_user)
    # If service not initialized, admins are always validators
    elif is_admin:
        is_validator = True

    # Store in session state for access by other tabs
    st.session_state.is_validator = is_validator

    # Admin test mode - allows admins to view app as different user roles
    test_mode_active = False
    if is_admin:
        with st.sidebar:
            st.markdown("---")
            st.markdown("### 🧪 Admin Test Mode")
            test_role = st.radio(
                "View app as:",
                options=["Admin (normal)", "Validator (non-admin)", "Regular User"],
                index=0,
                key="admin_test_mode_role",
                help="Test what different user roles see"
            )

            if test_role != "Admin (normal)":
                test_mode_active = True
                if test_role == "Validator (non-admin)":
                    st.info("🔧 **[ADMIN ONLY]** 🧪 Viewing as: **Validator** (can validate but not admin)")
                else:
                    st.info("🔧 **[ADMIN ONLY]** 🧪 Viewing as: **Regular User** (no validation access)")

    # Calculate effective roles based on test mode
    if test_mode_active:
        if test_role == "Validator (non-admin)":
            effective_is_admin = False
            effective_is_validator = True
        else:  # Regular User
            effective_is_admin = False
            effective_is_validator = False
    else:
        effective_is_admin = is_admin
        effective_is_validator = is_validator

    st.session_state.effective_is_admin = effective_is_admin

    if 'active_tab' not in st.session_state:
        st.session_state.active_tab = "📥 Data Input"

    # Define tab options based on user role
    if effective_is_admin:
        tab_options = [
            "📥 Data Input",
            "🎯 Assessment",
            "🔍 Validation",
            "📊 Reports",
            "ℹ️ Info",
            "⚙️ Admin"
        ]
    elif effective_is_validator:
        tab_options = [
            "📥 Data Input",
            "🎯 Assessment",
            "🔍 Validation",
            "📊 Reports",
            "ℹ️ Info"
        ]
    else:
        tab_options = [
            "📥 Data Input",
            "🎯 Assessment",
            "📊 Reports",
            "ℹ️ Info"
        ]

    # Use pills for navigation
    selected_tab = st.pills(
        "Navigation",
        tab_options,
        selection_mode="single",
        default=st.session_state.active_tab if st.session_state.active_tab in tab_options else tab_options[0],
        key="main_nav_tabs"
    )

    if selected_tab:
        st.session_state.active_tab = selected_tab

    # Clear file uploader if navigating away from data input
    if st.session_state.active_tab != "📥 Data Input" and 'excel_uploader' in st.session_state:
        del st.session_state.excel_uploader

    st.markdown("---")

    # Lazy load - only render the selected tab
    if st.session_state.active_tab == "📥 Data Input":
        render_data_input_tab()
    elif st.session_state.active_tab == "🎯 Assessment":
        render_assessment_tab()
    elif st.session_state.active_tab == "🔍 Validation":
        render_validation_tab()
    elif st.session_state.active_tab == "📊 Reports":
        render_reports_tab()
    elif st.session_state.active_tab == "ℹ️ Info":
        render_info_tab()
    elif st.session_state.active_tab == "⚙️ Admin":
        render_admin_tab()


if __name__ == "__main__":
    main()
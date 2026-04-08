"""
Session Management Component
Handles session state initialization and user authentication
"""

import streamlit as st
from SERVICES import DataService, ExcelService, AssessmentService
from data_validation import Validator
from config import FIELD_MAPPING


@st.cache_resource(show_spinner="Initializing connection...")
def get_data_service():
    """
    Get or create DataService instance (cached as resource)

    Uses @st.cache_resource to share the same DataService instance
    across all users and sessions, reusing the Snowflake connection.
    This significantly improves performance and reduces connection overhead.
    """
    return DataService()


@st.cache_resource(show_spinner=False)
def get_assessment_service():
    """Get or create AssessmentService instance (cached as resource)"""
    return AssessmentService()


@st.cache_resource(show_spinner=False)
def get_validator():
    """Get or create Validator instance (cached as resource)"""
    return Validator()


def initialize_services():
    """Initialize all service instances in session state"""

    # Initialize DataService using cached resource (reuses connection)
    if 'data_service' not in st.session_state:
        st.session_state.data_service = get_data_service()

    # Initialize ExcelService
    if 'excel_service' not in st.session_state:
        st.session_state.excel_service = ExcelService(
            st.session_state.data_service,
            FIELD_MAPPING
        )

    # Initialize AssessmentService using cached resource
    if 'assessment_service' not in st.session_state:
        st.session_state.assessment_service = get_assessment_service()

    # Initialize Validator using cached resource
    if 'validator' not in st.session_state:
        st.session_state.validator = get_validator()



def initialize_session_state():
    """Initialize all session state variables"""

    # FIRST: Initialize services (only once)
    initialize_services()
    
    # Initialize username
    if 'username' not in st.session_state or st.session_state.username == "Unknown":
        set_username()
    
    # Initialize hierarchy settings
    if 'current_hierarchy' not in st.session_state:
        st.session_state.current_hierarchy = "GP ID"
    
    if 'current_identifier' not in st.session_state:
        st.session_state.current_identifier = ""
    
    if 'assessment_results' not in st.session_state:
        st.session_state.assessment_results = None
    
    # Initialize lists
    if 'parts_list' not in st.session_state:
        st.session_state.parts_list = []
    
    if 'packaging_list' not in st.session_state:
        st.session_state.packaging_list = []
    
    if 'identifiers_list' not in st.session_state:
        st.session_state.identifiers_list = []
    
    if 'assessment_mode' not in st.session_state:
        st.session_state.assessment_mode = "Single Item"


def set_username():
    """Set username from Streamlit user context"""
    try:
        if hasattr(st, 'user') and st.user:
            email = st.user.get('email', '')
            if email:
                st.session_state.username = email.lower()
            else:
                st.session_state.username = "Unknown"
        else:
            st.session_state.username = "Unknown"
    except Exception as e:
        st.warning(f"Could not get username: {e}")
        st.session_state.username = "Unknown"


def clear_session_state(preserve_keys=None):
    """
    Clear session state except for specified keys
    
    Args:
        preserve_keys: List of keys to preserve during clearing
    """
    if preserve_keys is None:
        preserve_keys = ['data_service', 'assessment_service', 'validator', 
                        'username', 'current_hierarchy']
    
    for key in list(st.session_state.keys()):
        if key not in preserve_keys:
            del st.session_state[key]


def get_session_value(key, default=None):
    """
    Safely get a session state value with a default
    
    Args:
        key: Session state key
        default: Default value if key doesn't exist
    
    Returns:
        Session state value or default
    """
    return st.session_state.get(key, default)


def set_session_value(key, value):
    """
    Set a session state value
    
    Args:
        key: Session state key
        value: Value to set
    """
    st.session_state[key] = value
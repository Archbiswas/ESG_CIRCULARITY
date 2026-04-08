"""
Enhanced Sidebar Component with Hierarchy Model Selection
Supports both Product Line (GPID) and CID hierarchies
"""

import streamlit as st
from datetime import datetime
import json
import pandas as pd
from config import SYSTEM_ADMINS, DEBUG_MODE_ENABLED, DEBUG_MODE_DEFAULT, get_system_admins_from_db


def _create_manual_entry_skeleton(identifier: str, hierarchy_model: str, hierarchy_level: str,
                                  temp_division: str, temp_ba: str, temp_pg: str = None):
    """
    Create skeleton record in T_CIRCULARITY_ASSESSMENTS for manual entry
    This stores TEMP_DIVISION metadata so validation queries can find division for pending items
    """
    # Import hierarchy level configs (not currently used in this function, but available for future use)
    from config import GPID_HIERARCHY_LEVELS, CID_HIERARCHY_LEVELS, CID_COLUMN_MAPPINGS

    # Determine identifier column based on hierarchy
    if hierarchy_model == "Offering Tree (CID)":
        # Use centralized column mapping from config (supports 8 levels)
        id_column_unquoted = CID_COLUMN_MAPPINGS["identifier"].get(hierarchy_level)
        if id_column_unquoted:
            id_column = f'"{id_column_unquoted}"' if not id_column_unquoted.startswith('"') else id_column_unquoted
        else:
            # Fallback to CID column (should not happen with proper config)
            id_column = '"CID"'
    else:  # Product Line (GPID)
        gpid_hierarchy_map = {
            "Product Group": '"Product Group"',
            "Product Line 1": '"Product Line 1 Code"',
            "Product Line 2": '"Product Line 2 Code"',
            "Product Line 3": '"Product Line 3 Code"',
            "GP ID": '"GP ID"'
        }
        id_column = gpid_hierarchy_map.get(hierarchy_level, '"GP ID"')

    # Check if record already exists
    check_query = f"""
    SELECT COUNT(*) as cnt
    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
    WHERE {id_column} = ?
    """

    result = st.session_state.data_service.session.sql(check_query, [identifier]).to_pandas()

    if result['CNT'].iloc[0] > 0:
        # Record exists - update TEMP_* and Division columns
        update_query = f"""
        UPDATE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        SET
            TEMP_DIVISION = ?,
            TEMP_BUSINESS_AREA = ?,
            TEMP_PRODUCT_GROUP = ?,
            "Division" = ?,
            IDENTIFIER_SOURCE = 'MANUAL_ENTRY',
            IDENTIFIER_LEVEL = ?,
            FLAG_REVIEW_NEEDED = TRUE,
            LAST_MODIFIED = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
            MODIFIED_BY = ?
        WHERE {id_column} = ?
        """
        st.session_state.data_service.session.sql(update_query, [
            temp_division, temp_ba, temp_pg, temp_division,
            hierarchy_level,
            st.session_state.get('username', 'System'),
            identifier
        ]).collect()
    else:
        # Create new skeleton record
        # IMPORTANT: Set both TEMP_DIVISION (tracking) and "Division" (RLS filtering)
        insert_query = f"""
        INSERT INTO PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        ({id_column}, HIERARCHY_MODEL, TEMP_DIVISION, TEMP_BUSINESS_AREA, TEMP_PRODUCT_GROUP,
         "Division", IDENTIFIER_SOURCE, IDENTIFIER_LEVEL, FLAG_REVIEW_NEEDED, ASSESSMENT_STATUS,
         ASSESSMENT_DATE, ASSESSED_BY)
        VALUES (?, ?, ?, ?, ?, ?, 'MANUAL_ENTRY', ?, TRUE, 'Pending',
                CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ, ?)
        """
        st.session_state.data_service.session.sql(insert_query, [
            identifier, hierarchy_model, temp_division, temp_ba, temp_pg,
            temp_division, hierarchy_level, st.session_state.get('username', 'System')
        ]).collect()


def render_sidebar():
    """Render the enhanced sidebar with hierarchy model selection"""
    
    with st.sidebar:
        # Header and user info
        st.header("📊 Assessment Scope")
        st.write(f"Current user: {st.session_state.get('username', 'Unknown')}")

        # Check admin status using database (with fallback to config)
        from config import is_current_user_admin
        is_admin = is_current_user_admin()
        st.write(f"Is admin: {is_admin}")
        
        # Access scope expander
        render_access_scope()
        
        st.markdown("---")
        
        # FEATURE 1: Hierarchy Model Selection (MANDATORY)
        # Respect session state from Excel upload
        st.markdown("### 🔀 Select Hierarchy Model")
        current_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')
        model_options = ["Product Line (GPID)", "Offering Tree (CID)"]

        # Find index of current model
        try:
            model_index = model_options.index(current_model)
        except ValueError:
            model_index = 0  # Default to Product Line (GPID)

        hierarchy_model = st.radio(
            "Choose assessment hierarchy*",
            options=model_options,
            index=model_index,
            key="hierarchy_model_selection",
            help="Select the hierarchy model for your assessment"
        )

        # Store the selected model
        st.session_state.hierarchy_model = hierarchy_model
        
        st.markdown("---")
        
        if hierarchy_model == "Product Line (GPID)":
            # Existing Product Line hierarchy selection
            render_product_line_hierarchy()
        else:
            # New CID hierarchy selection
            render_cid_hierarchy()


        # Check admin status for debug mode toggle (use database)
        from config import is_current_user_admin
        is_admin = is_current_user_admin()

        if is_admin and DEBUG_MODE_ENABLED:
            st.markdown("---")
            st.markdown("### 🧪 Debug Controls")

            # Initialize debug mode in session state if not exists
            if 'debug_mode' not in st.session_state:
                st.session_state.debug_mode = DEBUG_MODE_DEFAULT

            # Debug mode toggle
            debug_mode = st.checkbox(
                "🐛 Enable Debug Mode",
                value=st.session_state.debug_mode,
                key="debug_mode_toggle",
                help="Show debug output, detailed logging, and troubleshooting information. Only visible to admins."
            )
            st.session_state.debug_mode = debug_mode

            if debug_mode:
                st.info("🔍 Debug mode active - detailed information will be shown")

                # Cache management
                if st.button("🔄 Clear Dropdown Cache", help="Clear cached hierarchy dropdown options (30min cache)"):
                    st.cache_data.clear()
                    st.success("✅ Cache cleared! Dropdown will reload with fresh data.")
                    st.rerun()

                # Additional dev switches (only when debug mode is on)
                st.checkbox(
                    "Bypass RLS for uploads",
                    key="dev_bypass_rls",
                    help="TEMPORARY: Allow saving uploads even if RLS would fail. Turn OFF before production use."
                )
                st.checkbox(
                    "Debug CID queries",
                    key="debug_cid",
                    help="Show detailed CID query information and results for troubleshooting"
                )

                # Dangerous actions section
                st.markdown("---")
                st.markdown("#### ⚠️ Dangerous Actions")

                with st.expander("🗑️ Clear Change Log", expanded=False):
                    st.warning("⚠️ **WARNING:** This will permanently delete change log records!")

                    delete_option = st.radio(
                        "Select what to delete:",
                        options=["Pending changes only (IS_VALIDATED IS NULL)", "ALL change log records"],
                        help="Choose scope of deletion"
                    )

                    confirm_text = st.text_input(
                        "Type 'DELETE' to confirm:",
                        key="confirm_delete_changelog",
                        help="Safety confirmation required"
                    )

                    if st.button("🗑️ Delete Change Log Records", type="secondary"):
                        if confirm_text == "DELETE":
                            try:
                                from snowflake.snowpark.context import get_active_session
                                session = get_active_session()

                                if delete_option == "Pending changes only (IS_VALIDATED IS NULL)":
                                    query = "DELETE FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG WHERE IS_VALIDATED IS NULL"
                                    scope = "pending"
                                else:
                                    query = "DELETE FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG"
                                    scope = "all"

                                # Execute deletion
                                result = session.sql(query).collect()

                                # Get count of deleted records
                                count_query = "SELECT COUNT(*) as CNT FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG"
                                remaining = session.sql(count_query).collect()[0]['CNT']

                                st.success(f"✅ Successfully deleted {scope} change log records!")
                                st.info(f"📊 Remaining records in change log: {remaining}")

                                # Clear any cached data
                                st.cache_data.clear()

                            except Exception as e:
                                st.error(f"❌ Error deleting change log: {str(e)}")
                        else:
                            st.error("❌ Please type 'DELETE' to confirm")


        # Quick actions
        st.markdown("---")
        render_quick_actions()


def render_access_scope():
    """Display user's access scope including role and validation permissions"""
    with st.expander("🔍 Your Access Scope"):
        from config import SYSTEM_ADMINS

        # Get RLS scope (divisions user can view)
        scope = st.session_state.data_service.get_allowed_scope()
        st.caption("📊 Data Source: V_CIRCULARITY_ASSESSMENTS_WITH_RLS + T_CIRCULARITY_APPROVERS")

        # Get user's role and validation permissions (use database for admin check)
        current_user = st.session_state.get('username', '')
        if 'data_service' in st.session_state:
            admins = get_system_admins_from_db(st.session_state.data_service.session)
        else:
            admins = [admin.lower() for admin in SYSTEM_ADMINS]
        is_admin = current_user.lower() in admins

        # Check if user is a validator
        validator_divisions = []
        validator_business_area = None
        is_validator = False
        if current_user:
            try:
                validator_query = """
                SELECT BUSINESS_AREA, DIVISION, IS_ACTIVE
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
                WHERE UPPER(APPROVER_EMAIL) = UPPER(?)
                AND IS_ACTIVE = TRUE
                """
                validator_df = st.session_state.data_service.session.sql(validator_query, [current_user]).to_pandas()
                if not validator_df.empty:
                    is_validator = True
                    # Get business area from first row (should be consistent)
                    validator_business_area = validator_df.iloc[0].get('BUSINESS_AREA')
                    # Collect all divisions from all rows
                    validator_divisions = validator_df['DIVISION'].dropna().tolist()
            except Exception as e:
                pass  # Silently fail if query doesn't work

        # Display role
        st.markdown("### 👤 Your Role")
        if is_admin:
            st.success("🔧 **System Admin** - Full access to all features")
        elif is_validator:
            st.success("✅ **Validator** - Can approve/reject assessments")
        else:
            st.info("📝 **Assessor** - Can submit assessments")

        st.markdown("---")

        # Display RLS data access (viewing permissions)
        st.markdown("### 📊 Data Access (View)")
        if not scope.empty:
            divisions = sorted(scope['DIVISION'].unique())
            st.success(f"✅ Access to {len(divisions)} divisions")

            # Display in a nice format
            cols = st.columns(3)
            for i, div in enumerate(divisions):
                cols[i % 3].write(f"• {div}")
        else:
            st.error("No data access found")

        # Display validation access if user is a validator
        if is_validator and validator_divisions:
            st.markdown("---")
            st.markdown("### ✅ Validation Access")

            # Check if user has 'All' access
            if 'All' in validator_divisions:
                st.info("**All divisions** (via RLS)")
                st.caption("You can validate any division you have RLS access to")
            elif validator_divisions:
                # User has specific division assignments
                if len(validator_divisions) == 1:
                    st.info(f"**Division:** {validator_divisions[0]} only")
                    st.caption("You can only validate assessments from this specific division")
                else:
                    st.info(f"**Divisions:** {len(validator_divisions)} assigned")
                    st.caption("You can validate assessments from your assigned divisions")
                    with st.expander(f"📋 {len(validator_divisions)} divisions you can validate"):
                        cols = st.columns(3)
                        for i, div in enumerate(sorted(validator_divisions)):
                            cols[i % 3].write(f"• {div}")
            elif validator_business_area and validator_business_area != 'All':
                # No specific divisions but has business area filter
                st.info(f"**Business Area:** {validator_business_area}")

                # Show which divisions this covers
                if validator_business_area == 'PA':
                    st.caption("You can validate all PA* and IA* divisions")
                else:
                    st.caption(f"You can validate all {validator_business_area}* divisions")

                # Show actual divisions from scope that match
                matching_divs = [d for d in divisions if d.startswith(validator_business_area)]
                if validator_business_area == 'PA':
                    matching_divs = [d for d in divisions if d.startswith('PA') or d.startswith('IA')]

                if matching_divs:
                    with st.expander(f"📋 {len(matching_divs)} divisions you can validate"):
                        cols = st.columns(3)
                        for i, div in enumerate(sorted(matching_divs)):
                            cols[i % 3].write(f"• {div}")
            else:
                # All divisions (DIVISION = NULL)
                st.info("**All divisions** (via RLS)")
                st.caption("You can validate any division you have RLS access to")
        elif is_admin:
            st.markdown("---")
            st.markdown("### ✅ Validation Access")
            st.info("**All divisions** (System Admin)")
            st.caption("You can validate assessments from any division")


def render_product_line_hierarchy():
    """Render Product Line (GPID) hierarchy selection"""
    st.markdown("### 📁 Product Line Hierarchy")

    # Hierarchy level selection - respect session state from Excel upload
    hierarchy_options = ["Product Group", "Product Line 1", "Product Line 2", "Product Line 3", "GP ID"]
    current_hierarchy = st.session_state.get('current_hierarchy', 'GP ID')

    # Find index of current hierarchy level, default to GP ID if not found
    try:
        default_index = hierarchy_options.index(current_hierarchy)
    except ValueError:
        default_index = 4  # GP ID

    hierarchy_level = st.selectbox(
        "Select Hierarchy Level",
        options=hierarchy_options,
        index=default_index,
        key="product_line_hierarchy_level",
        help="Choose the granularity level for assessment"
    )
    st.session_state.current_hierarchy = hierarchy_level
    
    # Assessment mode - respect session state from Excel upload
    current_mode = st.session_state.get('assessment_mode', 'Single Item')
    default_index = 0 if current_mode == 'Single Item' else 1

    assessment_mode = st.radio(
        "Assessment Mode",
        options=["Single Item", "Multiple Items"],
        index=default_index,
        key="gpid_assessment_mode_radio"
    )
    st.session_state.assessment_mode = assessment_mode
    
    # Item selection
    st.markdown("#### Select/Enter Items")
    
    if assessment_mode == "Single Item":
        render_single_gpid_selection(hierarchy_level)
    else:
        render_multiple_gpid_selection(hierarchy_level)
    
    # Scope summary
    render_gpid_scope_summary(hierarchy_level, assessment_mode)


def render_cid_hierarchy():
    """Render CID hierarchy selection matching GPID functionality"""
    st.markdown("### 🌳 Offering Tree (CID)")

    # Import CID hierarchy levels from config
    from config import CID_HIERARCHY_LEVELS
    cid_hierarchy_levels = CID_HIERARCHY_LEVELS

    # Respect session state from Excel upload
    current_cid_hierarchy = st.session_state.get('current_cid_hierarchy', cid_hierarchy_levels[-1])

    # Find index of current hierarchy level, default to last level (CID) if not found
    try:
        default_index = cid_hierarchy_levels.index(current_cid_hierarchy)
    except ValueError:
        default_index = len(cid_hierarchy_levels) - 1  # Default to "CID" (last level)

    hierarchy_level = st.selectbox(
        "Select CID Hierarchy Level",
        options=cid_hierarchy_levels,
        index=default_index,
        key="cid_hierarchy_level",
        help="Choose the granularity level for CID assessment"
    )
    st.session_state.current_cid_hierarchy = hierarchy_level

    # For the level number, we'll use a simpler mapping or default
    level_number = len(cid_hierarchy_levels) - cid_hierarchy_levels.index(hierarchy_level)

    # Assessment mode - respect session state from Excel upload
    current_cid_mode = st.session_state.get('cid_assessment_mode', 'Single Item')
    default_cid_index = 0 if current_cid_mode == 'Single Item' else 1

    assessment_mode = st.radio(
        "Assessment Mode",
        options=["Single Item", "Multiple Items"],
        index=default_cid_index,
        key="cid_assessment_mode"
    )

    # Item selection
    st.markdown("#### Select/Enter Items")

    if assessment_mode == "Single Item":
        render_single_cid_selection(hierarchy_level, level_number)
    else:
        render_multiple_cid_selection_new(hierarchy_level, level_number)

    # Scope summary
    render_cid_scope_summary(hierarchy_level, assessment_mode)


def render_single_cid_selection(hierarchy_level, level_number):
    """Render single CID item selection with manual entry option"""

    # Entry mode selection - choose between dropdown (verified) and manual entry (unverified)
    # Initialize entry mode in session state if not exists
    entry_mode_key = f"cid_entry_mode_{hierarchy_level}"
    if entry_mode_key not in st.session_state:
        st.session_state[entry_mode_key] = "Select from dropdown"

    # Don't show entry mode toggle for deepest level (Level 8) - always use text input for consistency
    # Import CID_HIERARCHY_LEVELS to check if we're at the deepest level
    from config import CID_HIERARCHY_LEVELS
    is_deepest_level = (hierarchy_level == CID_HIERARCHY_LEVELS[-1])  # Last level in list

    if is_deepest_level:
        render_cid_text_input_with_validation(hierarchy_level, level_number, allow_unverified=True)
    else:
        # For higher levels, show entry mode toggle
        st.markdown("##### Entry Mode")
        entry_mode = st.radio(
            "Choose entry method",
            options=["Select from dropdown", "Enter manually"],
            key=entry_mode_key,
            help="""
            **Select from dropdown**: Choose from verified identifiers in master data (recommended - instant validation)
            **Enter manually**: Enter new identifiers not yet in master data (will be flagged for admin review)
            """
        )

        if entry_mode == "Select from dropdown":
            # Show dropdown with verified identifiers
            options = st.session_state.data_service.get_hierarchy_options(hierarchy_level, hierarchy_model="Offering Tree (CID)")
            st.caption("📊 Data Source: V_CID_DIMENSION")

            if options:
                # Show dropdown with cached options
                identifier = render_cid_hierarchy_dropdown(options, hierarchy_level)
                # Set both the new variables (for hierarchy) and legacy variables (for assessment tab)
                st.session_state.current_cid_identifier = identifier
                st.session_state.cid_identifiers_list = [identifier] if identifier else []
                st.session_state.current_cid = identifier
                st.session_state.cid_list = [identifier] if identifier else []
                # Mark as verified
                st.session_state.cid_identifier_source = "VERIFIED"
            else:
                st.warning(f"⚠️ No {hierarchy_level} options found in master data. Switch to 'Enter manually' to enter an unverified identifier.")
                # Clear session state
                st.session_state.current_cid_identifier = ""
                st.session_state.cid_identifiers_list = []
                st.session_state.current_cid = ""
                st.session_state.cid_list = []
        else:
            # Show text input for manual entry
            render_cid_text_input_with_validation(hierarchy_level, level_number, allow_unverified=True)


def render_cid_text_input_with_validation(hierarchy_level, level_number, allow_unverified=True):
    """Render text input with validation and unverified identifier support"""

    identifier = st.text_input(
        f"Enter {hierarchy_level}",
        value=st.session_state.get('current_cid_identifier', ''),
        placeholder=f"e.g., {'9AAC188888' if hierarchy_level == 'CID' else '23738'}",
        help=f"Enter the {hierarchy_level} identifier",
        key=f"manual_{hierarchy_level}_input"
    )

    # Validate identifier if entered
    if identifier:
        identifier = identifier.strip()

        # Clear previous manual entry metadata when identifier changes
        # This prevents old session state from polluting validation of new identifiers
        previous_identifier = st.session_state.get('_last_validated_cid_identifier')
        if previous_identifier != identifier:
            st.session_state.pop('manual_entry_division', None)
            st.session_state.pop('manual_entry_ba', None)
            st.session_state.pop('manual_entry_product_group', None)
            st.session_state._last_validated_cid_identifier = identifier
            # Clear cached validation result when identifier changes
            st.session_state.pop('_cached_cid_detection', None)

        # First, try to detect hierarchy level for CIDs at deepest level
        # Check if we're at the deepest CID level (CID Level 8)
        from config import CID_HIERARCHY_LEVELS
        is_deepest_cid = (hierarchy_level == CID_HIERARCHY_LEVELS[-1])  # CID Level 8

        if is_deepest_cid:
            # Cache detection results to avoid repeated database queries for the same identifier
            cache_key = f"_cached_cid_detection_{identifier}"
            if cache_key not in st.session_state:
                # Detect hierarchy level (first time only)
                with st.spinner(f"Validating {identifier}..."):
                    detection_result = st.session_state.data_service.detect_cid_hierarchy_level(identifier)
                # Store in cache for future reruns
                st.session_state[cache_key] = detection_result
            else:
                # Use cached result (instant, no database query)
                detection_result = st.session_state[cache_key]

            if detection_result['found']:
                # Found in master data - verified
                st.success(f"✅ {identifier} exists in master data")
                breadcrumb = detection_result.get('breadcrumb')
                if breadcrumb:
                    with st.expander("📍 Show hierarchy path"):
                        st.code(breadcrumb, language=None)

                # Set session state
                st.session_state.current_cid_identifier = identifier
                st.session_state.cid_identifiers_list = [identifier]
                st.session_state.current_cid = identifier
                st.session_state.cid_list = [identifier]
                st.session_state.cid_identifier_source = "VERIFIED"
                st.session_state.cid_identifier_level = detection_result['detected_level']
                # Also set current_cid_hierarchy to ensure IDENTIFIER_LEVEL is saved correctly
                st.session_state.current_cid_hierarchy = detection_result['detected_level']
            else:
                # Not found in master data
                if allow_unverified:
                    st.warning(f"⚠️ **{identifier} not found in master data**")
                    st.info("""
                    **This identifier is not yet in V_CID_DIMENSION.**

                    Possible reasons:
                    - New product not yet synchronized
                    - Development/prototype product
                    - Typo in the identifier

                    You can proceed with this unverified identifier. It will be tracked as MANUAL_ENTRY.
                    """)

                    # Get user's allowed divisions for RLS validation
                    st.markdown("##### 📋 Required Information")
                    st.caption("Since this identifier is not in master data, please provide division information for RLS validation.")

                    user_scope = st.session_state.data_service.get_allowed_scope()
                    allowed_divisions = sorted(user_scope['DIVISION'].unique()) if not user_scope.empty else []

                    # Division selection
                    division_key = f"manual_division_{identifier}"
                    selected_division = st.selectbox(
                        "Division* (required for access control)",
                        options=[''] + allowed_divisions,
                        key=division_key,
                        help="""
                        Required for security: This identifier will only be visible to users with access to this division.
                        You can only select from divisions you have access to.
                        """
                    )

                    if selected_division:
                        # Auto-derive Business Area
                        ba_code = selected_division[:2]
                        st.info(f"ℹ️ **Business Area:** {ba_code} (auto-derived from Division)")

                        # Optional: Product group description for context
                        pg_key = f"manual_pg_{identifier}"
                        product_group_desc = st.text_input(
                            "Product Group Description (optional)",
                            key=pg_key,
                            help="Optional: Provide product group description for admin review context"
                        )

                        # Store in session state
                        st.session_state.manual_entry_division = selected_division
                        st.session_state.manual_entry_ba = ba_code
                        st.session_state.manual_entry_product_group = product_group_desc or None

                        # Show checkbox to proceed
                        proceed_key = f"proceed_unverified_{identifier}"
                        proceed = st.checkbox(
                            f"☑️ Proceed with unverified identifier '{identifier}'",
                            key=proceed_key,
                            help="Check this box to create an assessment with this unverified identifier"
                        )
                    else:
                        st.warning("⚠️ Please select a division to proceed")
                        proceed = False

                    if proceed and selected_division:
                        st.session_state.current_cid_identifier = identifier
                        st.session_state.cid_identifiers_list = [identifier]
                        st.session_state.current_cid = identifier
                        st.session_state.cid_list = [identifier]
                        st.session_state.cid_identifier_source = "MANUAL_ENTRY"
                        st.session_state.cid_identifier_level = hierarchy_level
                        st.session_state.current_cid_hierarchy = hierarchy_level

                        # Create skeleton record in T_CIRCULARITY_ASSESSMENTS to store TEMP_DIVISION
                        # This allows validation queries to find division for pending manual entries
                        try:
                            _create_manual_entry_skeleton(
                                identifier=identifier,
                                hierarchy_model="Offering Tree (CID)",
                                hierarchy_level=hierarchy_level,
                                temp_division=selected_division,
                                temp_ba=ba_code,
                                temp_pg=product_group_desc
                            )
                            st.success(f"✅ Skeleton record created for {identifier}")

                            # ADMIN DEBUG: Show detailed skeleton creation info (CID)
                            from config import is_current_user_admin
                            is_admin = is_current_user_admin()

                            if is_admin:
                                with st.expander("🔧 [ADMIN ONLY] Skeleton Creation Debug (CID)", expanded=True):
                                    st.write("### Skeleton Record Details")
                                    st.write("**Data Written to T_CIRCULARITY_ASSESSMENTS:**")
                                    st.json({
                                        "identifier": identifier,
                                        "hierarchy_model": "Offering Tree (CID)",
                                        "hierarchy_level": hierarchy_level,
                                        "TEMP_DIVISION": selected_division,
                                        "TEMP_BUSINESS_AREA": ba_code,
                                        "TEMP_PRODUCT_GROUP": product_group_desc,
                                        "Division": selected_division,
                                        "IDENTIFIER_SOURCE": "MANUAL_ENTRY",
                                        "FLAG_REVIEW_NEEDED": True,
                                        "ASSESSMENT_STATUS": "Pending"
                                    })

                                    # Verify in database
                                    st.write("**Database Verification:**")
                                    id_column = '"CID"'

                                    verify_query = f"""
                                    SELECT {id_column} as IDENTIFIER, HIERARCHY_MODEL, TEMP_DIVISION, "Division",
                                           IDENTIFIER_SOURCE, IDENTIFIER_LEVEL, FLAG_REVIEW_NEEDED, ASSESSMENT_STATUS
                                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                                    WHERE {id_column} = ?
                                    """

                                    try:
                                        verify_result = st.session_state.data_service.session.sql(verify_query, [identifier]).to_pandas()

                                        if not verify_result.empty:
                                            st.success("✅ Record found in database")
                                            st.dataframe(verify_result, use_container_width=True)

                                            row = verify_result.iloc[0]

                                            # Handle column name variations (pandas may change case)
                                            div_col = 'Division' if 'Division' in verify_result.columns else 'DIVISION'

                                            checks = {
                                                "TEMP_DIVISION populated": row.get('TEMP_DIVISION') == selected_division,
                                                "Division populated": row.get(div_col) == selected_division,
                                                "IDENTIFIER_SOURCE = MANUAL_ENTRY": row.get('IDENTIFIER_SOURCE') == 'MANUAL_ENTRY',
                                                "FLAG_REVIEW_NEEDED = TRUE": row.get('FLAG_REVIEW_NEEDED') == True
                                            }

                                            st.write("**Field Verification:**")
                                            for check_name, passed in checks.items():
                                                if passed:
                                                    st.success(f"✅ {check_name}")
                                                else:
                                                    st.error(f"❌ {check_name}")
                                        else:
                                            st.error("❌ Record NOT found in database after creation!")
                                    except Exception as e:
                                        st.error(f"❌ Error verifying record: {str(e)}")

                                    # Test RLS view visibility
                                    st.write("**RLS View Visibility Test:**")
                                    rls_query = f"""
                                    SELECT {id_column} as IDENTIFIER, "Division", TEMP_DIVISION, IDENTIFIER_SOURCE
                                    FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
                                    WHERE {id_column} = ?
                                    """

                                    try:
                                        rls_result = st.session_state.data_service.session.sql(rls_query, [identifier]).to_pandas()

                                        if not rls_result.empty:
                                            st.success("✅ Record visible in RLS view (will show in validation)")
                                            st.dataframe(rls_result, use_container_width=True)
                                        else:
                                            st.error("❌ Record NOT visible in RLS view!")
                                            st.warning("**This means validation tab will show 'Division: Unknown'**")
                                    except Exception as e:
                                        st.error(f"❌ Error checking RLS view: {str(e)}")
                        except Exception as e:
                            st.error(f"❌ Failed to create skeleton record for {identifier}")
                            st.error(f"Error details: {str(e)}")
                            import traceback
                            st.code(traceback.format_exc())
                            # Block assessment
                            st.session_state.current_cid_identifier = ""
                            st.session_state.cid_identifiers_list = []
                            st.session_state.current_cid = ""
                            st.session_state.cid_list = []
                    else:
                        # Don't set the identifier - block assessment
                        st.session_state.current_cid_identifier = ""
                        st.session_state.cid_identifiers_list = []
                        st.session_state.current_cid = ""
                        st.session_state.cid_list = []
                else:
                    st.error(f"❌ **{identifier} not found in master data**")
                    # Don't set the identifier - block assessment
                    st.session_state.current_cid_identifier = ""
                    st.session_state.cid_identifiers_list = []
                    st.session_state.current_cid = ""
                    st.session_state.cid_list = []
        else:
            # For other hierarchy levels (CID Line 2, etc.), validate differently
            # Cache validation results to avoid repeated database queries for the same identifier
            cache_key = f"_cached_cid_validation_{identifier}_{hierarchy_level}"
            if cache_key not in st.session_state:
                # Validate against dimension view (first time only)
                with st.spinner(f"Validating {identifier}..."):
                    validation_result = st.session_state.data_service.validate_identifiers_flexible(
                        [identifier],
                        "Offering Tree (CID)",
                        hierarchy_level
                    )
                # Store in cache for future reruns
                st.session_state[cache_key] = validation_result
            else:
                # Use cached result (instant, no database query)
                validation_result = st.session_state[cache_key]

            if validation_result['verified']:
                # Found in master data - verified
                st.success(f"✅ {identifier} exists in master data")

                # Show details if available
                if validation_result['details']:
                    detail = validation_result['details'][0]
                    with st.expander("📋 Show details"):
                        st.write(f"**CID:** {detail.get('CID', 'N/A')}")
                        st.write(f"**Name:** {detail.get('CID_NODE_NAME', 'N/A')}")
                        st.write(f"**Department:** {detail.get('CID_DEPARTMENT', 'N/A')}")

                # Set session state
                st.session_state.current_cid_identifier = identifier
                st.session_state.cid_identifiers_list = [identifier]
                st.session_state.current_cid = identifier
                st.session_state.cid_list = [identifier]
                st.session_state.cid_identifier_source = "VERIFIED"
                st.session_state.cid_identifier_level = hierarchy_level
                st.session_state.current_cid_hierarchy = hierarchy_level
            else:
                # Not found in master data
                if allow_unverified:
                    st.warning(f"⚠️ **{hierarchy_level} '{identifier}' not found in master data**")
                    st.info("""
                    **This identifier is not yet in V_CID_DIMENSION.**

                    Possible reasons:
                    - New product hierarchy not yet synchronized
                    - Development/prototype product line
                    - Typo in the identifier

                    You can proceed with this unverified identifier. It will be tracked as MANUAL_ENTRY.
                    """)

                    # Get user's allowed divisions for RLS validation
                    st.markdown("##### 📋 Required Information")
                    st.caption("Since this identifier is not in master data, please provide division information for RLS validation.")

                    user_scope = st.session_state.data_service.get_allowed_scope()
                    allowed_divisions = sorted(user_scope['DIVISION'].unique()) if not user_scope.empty else []

                    # Division selection
                    division_key = f"manual_division_{identifier}_{hierarchy_level}"
                    selected_division = st.selectbox(
                        "Division* (required for access control)",
                        options=[''] + allowed_divisions,
                        key=division_key,
                        help="""
                        Required for security: This identifier will only be visible to users with access to this division.
                        You can only select from divisions you have access to.
                        """
                    )

                    if selected_division:
                        # Auto-derive Business Area
                        ba_code = selected_division[:2]
                        st.info(f"ℹ️ **Business Area:** {ba_code} (auto-derived from Division)")

                        # Optional: Product group description for context
                        pg_key = f"manual_pg_{identifier}_{hierarchy_level}"
                        product_group_desc = st.text_input(
                            "Product Group Description (optional)",
                            key=pg_key,
                            help="Optional: Provide product group description for admin review context"
                        )

                        # Store in session state
                        st.session_state.manual_entry_division = selected_division
                        st.session_state.manual_entry_ba = ba_code
                        st.session_state.manual_entry_product_group = product_group_desc or None

                        # Show checkbox to proceed
                        proceed_key = f"proceed_unverified_{identifier}_{hierarchy_level}"
                        proceed = st.checkbox(
                            f"☑️ Proceed with unverified identifier '{identifier}'",
                            key=proceed_key,
                            help="Check this box to create an assessment with this unverified identifier"
                        )
                    else:
                        st.warning("⚠️ Please select a division to proceed")
                        proceed = False

                    if proceed and selected_division:
                        st.session_state.current_cid_identifier = identifier
                        st.session_state.cid_identifiers_list = [identifier]
                        st.session_state.current_cid = identifier
                        st.session_state.cid_list = [identifier]
                        st.session_state.cid_identifier_source = "MANUAL_ENTRY"
                        st.session_state.cid_identifier_level = hierarchy_level
                        st.session_state.current_cid_hierarchy = hierarchy_level

                        # Create skeleton record in T_CIRCULARITY_ASSESSMENTS to store TEMP_DIVISION
                        # This allows validation queries to find division for pending manual entries
                        try:
                            _create_manual_entry_skeleton(
                                identifier=identifier,
                                hierarchy_model="Offering Tree (CID)",
                                hierarchy_level=hierarchy_level,
                                temp_division=selected_division,
                                temp_ba=ba_code,
                                temp_pg=product_group_desc
                            )
                            st.success(f"✅ Skeleton record created for {identifier}")

                            # ADMIN DEBUG: Show detailed skeleton creation info (CID)
                            from config import is_current_user_admin
                            is_admin = is_current_user_admin()

                            if is_admin:
                                with st.expander("🔧 [ADMIN ONLY] Skeleton Creation Debug (CID)", expanded=True):
                                    st.write("### Skeleton Record Details")
                                    st.write("**Data Written to T_CIRCULARITY_ASSESSMENTS:**")
                                    st.json({
                                        "identifier": identifier,
                                        "hierarchy_model": "Offering Tree (CID)",
                                        "hierarchy_level": hierarchy_level,
                                        "TEMP_DIVISION": selected_division,
                                        "TEMP_BUSINESS_AREA": ba_code,
                                        "TEMP_PRODUCT_GROUP": product_group_desc,
                                        "Division": selected_division,
                                        "IDENTIFIER_SOURCE": "MANUAL_ENTRY",
                                        "FLAG_REVIEW_NEEDED": True,
                                        "ASSESSMENT_STATUS": "Pending"
                                    })

                                    # Verify in database
                                    st.write("**Database Verification:**")
                                    id_column = '"CID"'

                                    verify_query = f"""
                                    SELECT {id_column} as IDENTIFIER, HIERARCHY_MODEL, TEMP_DIVISION, "Division",
                                           IDENTIFIER_SOURCE, IDENTIFIER_LEVEL, FLAG_REVIEW_NEEDED, ASSESSMENT_STATUS
                                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                                    WHERE {id_column} = ?
                                    """

                                    try:
                                        verify_result = st.session_state.data_service.session.sql(verify_query, [identifier]).to_pandas()

                                        if not verify_result.empty:
                                            st.success("✅ Record found in database")
                                            st.dataframe(verify_result, use_container_width=True)

                                            row = verify_result.iloc[0]

                                            # Handle column name variations (pandas may change case)
                                            div_col = 'Division' if 'Division' in verify_result.columns else 'DIVISION'

                                            checks = {
                                                "TEMP_DIVISION populated": row.get('TEMP_DIVISION') == selected_division,
                                                "Division populated": row.get(div_col) == selected_division,
                                                "IDENTIFIER_SOURCE = MANUAL_ENTRY": row.get('IDENTIFIER_SOURCE') == 'MANUAL_ENTRY',
                                                "FLAG_REVIEW_NEEDED = TRUE": row.get('FLAG_REVIEW_NEEDED') == True
                                            }

                                            st.write("**Field Verification:**")
                                            for check_name, passed in checks.items():
                                                if passed:
                                                    st.success(f"✅ {check_name}")
                                                else:
                                                    st.error(f"❌ {check_name}")
                                        else:
                                            st.error("❌ Record NOT found in database after creation!")
                                    except Exception as e:
                                        st.error(f"❌ Error verifying record: {str(e)}")

                                    # Test RLS view visibility
                                    st.write("**RLS View Visibility Test:**")
                                    rls_query = f"""
                                    SELECT {id_column} as IDENTIFIER, "Division", TEMP_DIVISION, IDENTIFIER_SOURCE
                                    FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
                                    WHERE {id_column} = ?
                                    """

                                    try:
                                        rls_result = st.session_state.data_service.session.sql(rls_query, [identifier]).to_pandas()

                                        if not rls_result.empty:
                                            st.success("✅ Record visible in RLS view (will show in validation)")
                                            st.dataframe(rls_result, use_container_width=True)
                                        else:
                                            st.error("❌ Record NOT visible in RLS view!")
                                            st.warning("**This means validation tab will show 'Division: Unknown'**")
                                    except Exception as e:
                                        st.error(f"❌ Error checking RLS view: {str(e)}")
                        except Exception as e:
                            st.error(f"❌ Failed to create skeleton record for {identifier}")
                            st.error(f"Error details: {str(e)}")
                            import traceback
                            st.code(traceback.format_exc())
                            # Block assessment
                            st.session_state.current_cid_identifier = ""
                            st.session_state.cid_identifiers_list = []
                            st.session_state.current_cid = ""
                            st.session_state.cid_list = []
                    else:
                        # Don't set the identifier - block assessment
                        st.session_state.current_cid_identifier = ""
                        st.session_state.cid_identifiers_list = []
                        st.session_state.current_cid = ""
                        st.session_state.cid_list = []
                else:
                    st.error(f"❌ **{identifier} not found in master data**")
                    # Don't set the identifier - block assessment
                    st.session_state.current_cid_identifier = ""
                    st.session_state.cid_identifiers_list = []
                    st.session_state.current_cid = ""
                    st.session_state.cid_list = []
    else:
        # No identifier entered - clear session state
        st.session_state.current_cid_identifier = ""
        st.session_state.cid_identifiers_list = []
        st.session_state.current_cid = ""
        st.session_state.cid_list = []


def render_multiple_cid_selection_new(hierarchy_level, level_number):
    """Render multiple CID item selection"""
    st.info("💡 **Tip:** Paste one identifier per line, then press Ctrl+Enter or click outside the box to validate")

    # Pre-populate with identifiers from Excel upload if available
    default_text = ""
    if st.session_state.get('cid_from_excel_upload', False) and st.session_state.get('cid_identifiers_list'):
        default_text = "\n".join(st.session_state.cid_identifiers_list)
        st.session_state.cid_from_excel_upload = False  # Clear flag after using

    identifiers_text = st.text_area(
        f"Enter {hierarchy_level} codes",
        value=default_text,
        key="cid_identifiers_input",
        height=150,
        placeholder="Enter codes only:\n9AAC174377\n9AAC100843\n9AAC100014",
        help="Enter CID codes one per line. Validation happens when you finish typing."
    )

    if identifiers_text:
        # Parse and validate
        raw_ids = identifiers_text.strip().split('\n')
        valid_ids = []
        invalid_ids = []

        with st.spinner("Validating CID identifiers..."):
            for raw_id in raw_ids:
                clean_id = raw_id.strip()
                if clean_id:
                    if st.session_state.data_service.verify_cid_identifier_exists(clean_id, hierarchy_level, level_number):
                        valid_ids.append(clean_id)
                    else:
                        invalid_ids.append(clean_id)

        # Show validation results
        col1, col2 = st.columns(2)
        with col1:
            st.metric("✅ Valid", len(valid_ids))
        with col2:
            st.metric("❌ Invalid", len(invalid_ids))

        # Show invalid IDs prominently (not hidden in expander)
        if invalid_ids:
            st.error(f"⚠️ **{len(invalid_ids)} invalid identifier(s) found - these will be skipped:**")
            # Show first 5 invalid IDs directly, rest in expander
            for inv_id in invalid_ids[:5]:
                st.text(f"  ❌ {inv_id}")
            if len(invalid_ids) > 5:
                with st.expander(f"Show {len(invalid_ids) - 5} more invalid IDs"):
                    for inv_id in invalid_ids[5:]:
                        st.text(f"  ❌ {inv_id}")

        # Set both the new variables (for hierarchy) and legacy variables (for assessment tab)
        st.session_state.cid_identifiers_list = valid_ids
        st.session_state.cid_identifiers_text = identifiers_text
        st.session_state.current_cid_identifier = valid_ids[0] if valid_ids else ""

        # Also set the variables that assessment tab expects
        st.session_state.cid_list = valid_ids
        st.session_state.current_cid = valid_ids[0] if valid_ids else ""


def render_cid_hierarchy_dropdown(options, hierarchy_level):
    """Render a formatted dropdown for CID hierarchy selection"""
    display_dict = {"Select...": ""}
    code_to_display = {}

    for code, display in options:
        # Use the display value as provided
        display_dict[display] = code
        code_to_display[code] = display

    selected_display = st.selectbox(
        f"Select {hierarchy_level}",
        options=list(display_dict.keys()),
        index=0,
        help=f"Select a {hierarchy_level} from the available options"
    )

    identifier = display_dict[selected_display]

    # Show selection feedback
    if identifier and identifier != "":
        st.info(f"Selected: {selected_display}")

    return identifier


def render_cid_scope_summary(hierarchy_level, assessment_mode):
    """Render CID assessment scope summary"""
    if st.session_state.get('cid_identifiers_list'):
        st.markdown("---")
        st.markdown("**📋 Assessment Scope**")

        if assessment_mode == "Single Item":
            identifier = st.session_state.get('current_cid_identifier')
            if identifier:
                child_count = st.session_state.data_service.get_child_count(identifier, hierarchy_level, hierarchy_model="Offering Tree (CID)")
                st.info(f"📦 Includes {child_count} child items")
        else:
            st.success(f"📦 {len(st.session_state.cid_identifiers_list)} items selected")


def render_single_cid_input():
    """Render single CID input"""
    cid = st.text_input(
        "Enter CID (Node CID)",
        value=st.session_state.get('current_cid', ''),
        placeholder="e.g., 9AAC174377",
        help="Enter a CID to assess"
    )
    
    if cid:
        # Validate CID
        with st.spinner("Validating CID..."):
            validation = st.session_state.data_service.validate_cids([cid])
        
        if validation['valid']:
            st.success(f"✅ Valid CID: {cid}")
            
            # Show CID details
            details = validation['details'][0]
            with st.expander("CID Details", expanded=True):
                st.write(f"**Name:** {details.get('CID_NODE_NAME', 'N/A')}")
                st.write(f"**Level:** {details.get('CID_TREE_LEVEL', 'N/A')}")
                st.write(f"**Department:** {details.get('CID_DEPARTMENT', 'N/A')}")
                st.write(f"**Division:** {details.get('DIVISION_CODE', 'N/A')}")
                
                # Show hierarchy
                if st.checkbox("Show full hierarchy"):
                    hierarchy = st.session_state.data_service.get_cid_hierarchy(cid)
                    if not hierarchy.empty:
                        st.dataframe(
                            hierarchy[['CID', 'CID_NODE_NAME', 'CID_TREE_LEVEL', 'RELATIONSHIP']],
                            use_container_width=True
                        )
            
            st.session_state.current_cid = cid
            st.session_state.cid_list = [cid]
            
            # Show child count
            child_cids = st.session_state.data_service.get_child_cids(cid)
            if child_cids:
                st.info(f"📦 This CID has {len(child_cids)} child CIDs")
        else:
            st.error(f"❌ Invalid CID: {cid}")
            st.session_state.current_cid = ""
            st.session_state.cid_list = []


def render_multiple_cid_input():
    """Render multiple CID input"""
    st.info("Paste CIDs, one per line")
    
    cid_text = st.text_area(
        "Enter CIDs",
        value=st.session_state.get('cid_text', ''),
        height=150,
        placeholder="9AAC174377\n9AAC100843\n9AAC100014",
        help="Enter multiple CIDs, one per line"
    )
    
    if cid_text:
        # Parse CIDs
        cid_list = [cid.strip() for cid in cid_text.split('\n') if cid.strip()]
        
        if cid_list:
            # Validate CIDs
            with st.spinner(f"Validating {len(cid_list)} CIDs..."):
                validation = st.session_state.data_service.validate_cids(cid_list)
            
            # Show validation results
            col1, col2 = st.columns(2)
            with col1:
                st.metric("✅ Valid", len(validation['valid']))
            with col2:
                st.metric("❌ Invalid", len(validation['invalid']))
            
            # Show invalid CIDs if any
            if validation['invalid']:
                with st.expander("Invalid CIDs"):
                    for invalid_cid in validation['invalid']:
                        st.text(f"❌ {invalid_cid}")
            
            # Show valid CID details
            if validation['valid']:
                with st.expander(f"Valid CIDs ({len(validation['valid'])})"):
                    for detail in validation['details']:
                        st.text(f"• {detail['CID']} - {detail['CID_NODE_NAME']} (Level {detail['CID_TREE_LEVEL']})")
            
            st.session_state.cid_list = validation['valid']
            st.session_state.current_cid = validation['valid'][0] if validation['valid'] else ""
            st.session_state.cid_text = cid_text


def render_cid_search():
    """Render CID search interface"""
    search_term = st.text_input(
        "Search for CID",
        placeholder="Enter CID or name...",
        help="Search by CID or node name"
    )
    
    if search_term and len(search_term) >= 3:
        with st.spinner("Searching..."):
            results = st.session_state.data_service.search_cids(search_term, limit=20)
        
        if not results.empty:
            st.write(f"Found {len(results)} results")
            
            # Let user select from results
            selected_idx = st.selectbox(
                "Select CID",
                options=range(len(results)),
                format_func=lambda i: f"{results.iloc[i]['CID']} - {results.iloc[i]['CID_NODE_NAME']} (Level {results.iloc[i]['CID_TREE_LEVEL']})"
            )
            
            if st.button("Use Selected CID"):
                selected_cid = results.iloc[selected_idx]['CID']
                st.session_state.current_cid = selected_cid
                st.session_state.cid_list = [selected_cid]
                st.success(f"Selected: {selected_cid}")
        else:
            st.warning("No results found")


def render_single_gpid_selection(hierarchy_level):
    """Render single GPID item selection with manual entry option"""

    # Entry mode selection - choose between dropdown (verified) and manual entry (unverified)
    # Initialize entry mode in session state if not exists
    entry_mode_key = f"gpid_entry_mode_{hierarchy_level}"
    if entry_mode_key not in st.session_state:
        st.session_state[entry_mode_key] = "Select from dropdown"

    if hierarchy_level == "GP ID":
        # For GP ID, always use text input with validation
        render_gpid_text_input_with_validation(hierarchy_level, allow_unverified=True)
    else:
        # For other levels, show entry mode toggle
        st.markdown("##### Entry Mode")
        entry_mode = st.radio(
            "Choose entry method",
            options=["Select from dropdown", "Enter manually"],
            key=entry_mode_key,
            help="""
            **Select from dropdown**: Choose from verified identifiers in master data (recommended - instant validation)
            **Enter manually**: Enter new identifiers not yet in master data (will be flagged for admin review)
            """
        )

        if entry_mode == "Select from dropdown":
            # Show dropdown with verified identifiers
            options = st.session_state.data_service.get_hierarchy_options(hierarchy_level)
            st.caption("📊 Data Source: V_GPID_DIMENSION")

            if options:
                identifier = render_hierarchy_dropdown(options, hierarchy_level)
                st.session_state.current_identifier = identifier
                st.session_state.identifiers_list = [identifier] if identifier else []
                # Mark as verified
                st.session_state.gpid_identifier_source = "VERIFIED"
            else:
                st.warning(f"⚠️ No {hierarchy_level} options found in master data. Switch to 'Enter manually' to enter an unverified identifier.")
                # Clear session state
                st.session_state.current_identifier = ""
                st.session_state.identifiers_list = []
        else:
            # Show text input for manual entry
            render_gpid_text_input_with_validation(hierarchy_level, allow_unverified=True)


def render_gpid_text_input_with_validation(hierarchy_level, allow_unverified=True):
    """Render GPID text input with validation and unverified identifier support"""

    identifier = st.text_input(
        f"Enter {hierarchy_level}",
        value=st.session_state.get('current_identifier', ''),
        placeholder=f"e.g., {'ABB1ABC123456R0001' if hierarchy_level == 'GP ID' else '001'}",
        help=f"Enter the {hierarchy_level} identifier",
        key=f"manual_{hierarchy_level}_input"
    )

    # Validate identifier if entered
    if identifier:
        identifier = identifier.strip()

        # Clear previous manual entry metadata when identifier changes
        # This prevents old session state from polluting validation of new identifiers
        previous_identifier = st.session_state.get('_last_validated_gpid_identifier')
        if previous_identifier != identifier:
            st.session_state.pop('manual_entry_division', None)
            st.session_state.pop('manual_entry_ba', None)
            st.session_state.pop('manual_entry_product_group', None)
            st.session_state._last_validated_gpid_identifier = identifier
            # Clear cached validation result when identifier changes
            st.session_state.pop('_cached_gpid_validation', None)

        # Cache validation results to avoid repeated database queries for the same identifier
        cache_key = f"_cached_gpid_validation_{identifier}_{hierarchy_level}"
        if cache_key not in st.session_state:
            # Validate against dimension view (first time only)
            with st.spinner(f"Validating {identifier}..."):
                validation_result = st.session_state.data_service.validate_identifiers_flexible(
                    [identifier],
                    "Product Line (GPID)",
                    hierarchy_level
                )
            # Store in cache for future reruns
            st.session_state[cache_key] = validation_result
        else:
            # Use cached result (instant, no database query)
            validation_result = st.session_state[cache_key]

        if validation_result['verified']:
            # Found in master data - verified
            st.success(f"✅ {identifier} exists in master data")

            # Show details if available
            if validation_result['details']:
                detail = validation_result['details'][0]
                with st.expander("📋 Show details"):
                    st.write(f"**GP ID:** {detail.get('GP ID', 'N/A')}")
                    st.write(f"**Product Name:** {detail.get('Product Name', 'N/A')}")
                    st.write(f"**Division:** {detail.get('Division', 'N/A')}")

            # Set session state
            st.session_state.current_identifier = identifier
            st.session_state.identifiers_list = [identifier]
            st.session_state.gpid_identifier_source = "VERIFIED"
            st.session_state.gpid_identifier_level = hierarchy_level
        else:
            # Not found in master data
            if allow_unverified:
                st.warning(f"⚠️ **{hierarchy_level} '{identifier}' not found in master data**")
                st.info(f"""
                **This identifier is not yet in V_GPID_DIMENSION.**

                Possible reasons:
                - New product not yet synchronized
                - Development/prototype product
                - Typo in the identifier

                You can proceed with this unverified identifier. It will be tracked as MANUAL_ENTRY.
                """)

                # Get user's allowed divisions for RLS validation
                st.markdown("##### 📋 Required Information")
                st.caption("Since this identifier is not in master data, please provide division information for RLS validation.")

                user_scope = st.session_state.data_service.get_allowed_scope()
                allowed_divisions = sorted(user_scope['DIVISION'].unique()) if not user_scope.empty else []

                # Division selection
                division_key = f"manual_division_{identifier}"
                selected_division = st.selectbox(
                    "Division* (required)",
                    options=[''] + allowed_divisions,
                    key=division_key,
                    help="Select the division this identifier belongs to. You can only select from your allowed divisions."
                )

                if selected_division:
                    # Auto-derive Business Area
                    ba_code = selected_division[:2]
                    st.info(f"ℹ️ **Business Area:** {ba_code} (auto-derived from Division)")

                    # Optional: Product group description for context
                    pg_key = f"manual_pg_{identifier}"
                    product_group_desc = st.text_input(
                        "Product Group Description (optional)",
                        key=pg_key,
                        help="Optional: Provide product group description for admin review context"
                    )

                    # Store in session state
                    st.session_state.manual_entry_division = selected_division
                    st.session_state.manual_entry_ba = ba_code
                    st.session_state.manual_entry_product_group = product_group_desc or None

                    # Show checkbox to proceed
                    proceed_key = f"proceed_unverified_{identifier}"
                    proceed = st.checkbox(
                        f"☑️ Proceed with unverified identifier '{identifier}'",
                        key=proceed_key,
                        help="Check this box to create an assessment with this unverified identifier"
                    )
                else:
                    st.warning("⚠️ Please select a division to proceed")
                    proceed = False

                if proceed and selected_division:
                    st.session_state.current_identifier = identifier
                    st.session_state.identifiers_list = [identifier]
                    st.session_state.gpid_identifier_source = "MANUAL_ENTRY"
                    st.session_state.gpid_identifier_level = hierarchy_level

                    # Create skeleton record in T_CIRCULARITY_ASSESSMENTS to store TEMP_DIVISION
                    # This allows validation queries to find division for pending manual entries
                    try:
                        _create_manual_entry_skeleton(
                            identifier=identifier,
                            hierarchy_model="Product Line (GPID)",
                            hierarchy_level=hierarchy_level,
                            temp_division=selected_division,
                            temp_ba=ba_code,
                            temp_pg=product_group_desc
                        )
                        st.success(f"✅ Skeleton record created for {identifier}")

                        # ADMIN DEBUG: Show detailed skeleton creation info
                        from config import is_current_user_admin
                        is_admin = is_current_user_admin()

                        if is_admin:
                            with st.expander("🔧 [ADMIN ONLY] Skeleton Creation Debug", expanded=True):
                                st.write("### Skeleton Record Details")

                                # Show what was written
                                st.write("**Data Written to T_CIRCULARITY_ASSESSMENTS:**")
                                st.json({
                                    "identifier": identifier,
                                    "hierarchy_model": "Product Line (GPID)",
                                    "hierarchy_level": hierarchy_level,
                                    "TEMP_DIVISION": selected_division,
                                    "TEMP_BUSINESS_AREA": ba_code,
                                    "TEMP_PRODUCT_GROUP": product_group_desc,
                                    "Division": selected_division,  # CRITICAL for RLS
                                    "IDENTIFIER_SOURCE": "MANUAL_ENTRY",
                                    "FLAG_REVIEW_NEEDED": True,
                                    "ASSESSMENT_STATUS": "Pending"
                                })

                                # Verify in database
                                st.write("**Database Verification:**")
                                gpid_hierarchy_map = {
                                    "Product Group": '"Product Group"',
                                    "Product Line 1": '"Product Line 1 Code"',
                                    "Product Line 2": '"Product Line 2 Code"',
                                    "Product Line 3": '"Product Line 3 Code"',
                                    "GP ID": '"GP ID"'
                                }
                                id_column = gpid_hierarchy_map.get(hierarchy_level, '"GP ID"')

                                verify_query = f"""
                                SELECT
                                    {id_column} as IDENTIFIER,
                                    HIERARCHY_MODEL,
                                    TEMP_DIVISION,
                                    "Division",
                                    IDENTIFIER_SOURCE,
                                    IDENTIFIER_LEVEL,
                                    FLAG_REVIEW_NEEDED,
                                    ASSESSMENT_STATUS,
                                    ASSESSMENT_DATE,
                                    ASSESSED_BY
                                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                                WHERE {id_column} = ?
                                """

                                try:
                                    verify_result = st.session_state.data_service.session.sql(
                                        verify_query, [identifier]
                                    ).to_pandas()

                                    if not verify_result.empty:
                                        st.success("✅ Record found in database")
                                        st.dataframe(verify_result, use_container_width=True)

                                        # Check critical fields
                                        row = verify_result.iloc[0]
                                        checks = {
                                            "TEMP_DIVISION populated": row['TEMP_DIVISION'] == selected_division,
                                            "Division populated": row['DIVISION'] == selected_division,
                                            "IDENTIFIER_SOURCE = MANUAL_ENTRY": row['IDENTIFIER_SOURCE'] == 'MANUAL_ENTRY',
                                            "FLAG_REVIEW_NEEDED = TRUE": row['FLAG_REVIEW_NEEDED'] == True
                                        }

                                        st.write("**Field Verification:**")
                                        for check_name, passed in checks.items():
                                            if passed:
                                                st.success(f"✅ {check_name}")
                                            else:
                                                st.error(f"❌ {check_name}")
                                    else:
                                        st.error("❌ Record NOT found in database after creation!")
                                        st.write(f"Query used: {verify_query}")
                                        st.write(f"Identifier: {identifier}")

                                except Exception as e:
                                    st.error(f"❌ Error verifying record: {str(e)}")

                                # Test RLS view visibility
                                st.write("**RLS View Visibility Test:**")
                                rls_query = f"""
                                SELECT
                                    {id_column} as IDENTIFIER,
                                    "Division",
                                    TEMP_DIVISION,
                                    IDENTIFIER_SOURCE
                                FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
                                WHERE {id_column} = ?
                                """

                                try:
                                    rls_result = st.session_state.data_service.session.sql(
                                        rls_query, [identifier]
                                    ).to_pandas()

                                    if not rls_result.empty:
                                        st.success("✅ Record visible in RLS view (will show in validation)")
                                        st.dataframe(rls_result, use_container_width=True)
                                    else:
                                        st.error("❌ Record NOT visible in RLS view!")
                                        st.warning("""
                                        **This means validation tab will show 'Division: Unknown'**

                                        Possible causes:
                                        1. Division column is NULL or empty
                                        2. RLS filtering blocks record (user doesn't have access)
                                        3. Division format doesn't match RLS rules
                                        """)

                                        # Show user's allowed divisions
                                        user_scope = st.session_state.data_service.get_allowed_scope()
                                        st.write(f"**Your allowed divisions:** {list(user_scope['DIVISION'].unique())}")
                                        st.write(f"**Selected division:** {selected_division}")
                                        st.write(f"**Division match:** {selected_division in user_scope['DIVISION'].unique()}")

                                except Exception as e:
                                    st.error(f"❌ Error checking RLS view: {str(e)}")
                    except Exception as e:
                        # Show error to user for debugging
                        st.error(f"❌ Failed to create skeleton record for {identifier}")
                        st.error(f"Error details: {str(e)}")
                        import traceback
                        st.code(traceback.format_exc())
                        # Don't allow assessment to proceed without skeleton
                        st.session_state.current_identifier = ""
                        st.session_state.identifiers_list = []
                else:
                    # Don't set the identifier - block assessment
                    st.session_state.current_identifier = ""
                    st.session_state.identifiers_list = []
            else:
                st.error(f"❌ **{identifier} not found in master data**")
                # Don't set the identifier - block assessment
                st.session_state.current_identifier = ""
                st.session_state.identifiers_list = []
    else:
        st.session_state.current_identifier = ""
        st.session_state.identifiers_list = []


def render_multiple_gpid_selection(hierarchy_level):
    """Render multiple GPID item selection"""
    st.info("💡 **Tip:** Paste one identifier per line, then press Ctrl+Enter or click outside the box to validate")

    identifiers_text = st.text_area(
        f"Enter {hierarchy_level} codes",
        key="gpid_identifiers_input",
        height=150,
        placeholder="Enter codes only:\n001\n002\n003",
        help="Enter codes one per line. Validation happens when you finish typing."
    )

    if identifiers_text:
        # Parse and validate
        raw_ids = identifiers_text.strip().split('\n')
        clean_ids = [raw_id.strip() for raw_id in raw_ids if raw_id.strip()]

        # BATCH VALIDATION: Check all identifiers at once (much faster)
        with st.spinner("Validating identifiers..."):
            validation_results = st.session_state.data_service.verify_identifiers_batch(clean_ids, hierarchy_level)

            valid_ids = [id for id, exists in validation_results.items() if exists]
            invalid_ids = [id for id, exists in validation_results.items() if not exists]

        # Show validation results
        col1, col2 = st.columns(2)
        with col1:
            st.metric("✅ Valid", len(valid_ids))
        with col2:
            st.metric("❌ Invalid", len(invalid_ids))

        # Show invalid IDs prominently (not hidden in expander)
        if invalid_ids:
            st.error(f"⚠️ **{len(invalid_ids)} invalid identifier(s) found - these will be skipped:**")
            # Show first 5 invalid IDs directly, rest in expander
            for inv_id in invalid_ids[:5]:
                st.text(f"  ❌ {inv_id}")
            if len(invalid_ids) > 5:
                with st.expander(f"Show {len(invalid_ids) - 5} more invalid IDs"):
                    for inv_id in invalid_ids[5:]:
                        st.text(f"  ❌ {inv_id}")

        st.session_state.identifiers_list = valid_ids
        st.session_state.identifiers_text = identifiers_text
        st.session_state.current_identifier = valid_ids[0] if valid_ids else ""


def render_hierarchy_dropdown(options, hierarchy_level):
    """Render a formatted dropdown for hierarchy selection"""
    display_dict = {"Select...": ""}
    code_to_display = {}

    for code, display in options:
        # Use the display value as provided (no additional formatting)
        display_dict[display] = code
        code_to_display[code] = display

    # Check if there's a current identifier in session state (e.g., from Excel upload)
    current_identifier = st.session_state.get('current_identifier', '')
    default_index = 0  # Default to "Select..."

    if current_identifier:
        # Try to find the current identifier in the options
        if current_identifier in code_to_display:
            # Found the code, get its display value
            current_display = code_to_display[current_identifier]
            try:
                default_index = list(display_dict.keys()).index(current_display)
            except ValueError:
                default_index = 0

    selected_display = st.selectbox(
        f"Select {hierarchy_level}",
        options=list(display_dict.keys()),
        index=default_index,
        help=f"Select a {hierarchy_level}"
    )

    identifier = display_dict[selected_display]

    # Simplified display - don't show redundant code/description
    if identifier and identifier != "":
        st.info(f"Selected: {selected_display}")

    return identifier


def render_gpid_scope_summary(hierarchy_level, assessment_mode):
    """Render GPID assessment scope summary"""
    if st.session_state.get('identifiers_list'):
        st.markdown("---")
        st.markdown("**📋 Assessment Scope**")
        
        if assessment_mode == "Single Item":
            identifier = st.session_state.get('current_identifier')
            if identifier and hierarchy_level != "GP ID":
                child_count = st.session_state.data_service.get_child_count(identifier, hierarchy_level)
                st.info(f"📦 Includes {child_count} products")
        else:
            st.success(f"📦 {len(st.session_state.identifiers_list)} items selected")


def render_quick_actions():
    """Render quick action buttons"""
    st.markdown("### ⚡ Quick Actions")

    # Check if user is admin
    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    # Show 2 columns for normal users, 3 for admins
    if is_admin:
        col1, col2, col3 = st.columns(3)
    else:
        col1, col2 = st.columns(2)

    with col1:
        if st.button("🔄 Clear Form", use_container_width=True, help="Clear all form inputs and reset session"):
            from COMPONENTS.session_manager import clear_session_state
            clear_session_state()
            st.rerun()

    with col2:
        if st.button("📊 Export Data", use_container_width=True, help="Export current selection as JSON"):
            export_current_selection()

    # Admin-only: Clear Cache button
    if is_admin:
        with col3:
            if st.button("🗑️ Clear Cache", use_container_width=True, help="[ADMIN ONLY] Clear all cached data (hierarchy options, etc.)"):
                # Clear Streamlit cache
                st.cache_data.clear()
                st.success("✅ Cache cleared!")
                st.rerun()


def export_current_selection():
    """Export current selection as JSON"""
    hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')

    if hierarchy_model == "Product Line (GPID)":
        identifiers = st.session_state.get('identifiers_list', [])
        hierarchy_level = st.session_state.get('current_hierarchy', 'GP ID')
    else:
        # Handle both the new enhanced CID selection and the old direct CID input
        identifiers = st.session_state.get('cid_identifiers_list',
                                         st.session_state.get('cid_list', []))
        hierarchy_level = st.session_state.get('current_cid_hierarchy', 'CID Level 8')

    if identifiers:
        export_data = {
            'hierarchy_model': hierarchy_model,
            'hierarchy_level': hierarchy_level,
            'identifiers': identifiers,
            'timestamp': datetime.now().isoformat()
        }

        json_str = json.dumps(export_data, indent=2)
        st.download_button(
            label="Download JSON",
            data=json_str,
            file_name=f"selection_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
            mime="application/json"
        )
"""
Improved Validation Tab for 4-Eye Principle
Enhanced with item selection, division filtering, and access scope display
"""

import streamlit as st
import pandas as pd
import time
from typing import Dict, Any, Tuple
from datetime import datetime
from snowflake.snowpark.context import get_active_session
from SERVICES import ChangeLogService
from SERVICES.logging_service import logger
from SERVICES.change_log_service import normalize_kpi_value


def check_for_child_assessments(data_service, identifier: str, hierarchy_model: str, hierarchy_level: str):
    """
    Check if there are existing child assessments that would be affected by approving this assessment
    Returns dict with conflict info or None if no conflicts
    """
    # Import config for dynamic level checking
    from config import GPID_HIERARCHY_LEVELS, CID_HIERARCHY_LEVELS, CID_COLUMN_MAPPINGS

    # Get deepest levels for both hierarchies
    gpid_deepest = list(GPID_HIERARCHY_LEVELS.keys())[-1]  # "GP ID"
    cid_deepest = CID_HIERARCHY_LEVELS[-1]  # "CID Level 8"

    # Only check for higher-level assessments (not deepest levels which have no children)
    if hierarchy_level in [gpid_deepest, cid_deepest]:
        return None

    try:
        # Define hierarchy relationships
        if hierarchy_model == "Product Line (GPID)":
            hierarchy_map = {
                "Product Group": ["Product Line 1", "Product Line 2", "Product Line 3", "GP ID"],
                "Product Line 1": ["Product Line 2", "Product Line 3", "GP ID"],
                "Product Line 2": ["Product Line 3", "GP ID"],
                "Product Line 3": ["GP ID"]
            }
            column_map = {
                "Product Group": '"Product Group"',
                "Product Line 1": '"Product Line 1 Code"',
                "Product Line 2": '"Product Line 2 Code"',
                "Product Line 3": '"Product Line 3 Code"',
                "GP ID": '"GP ID"'
            }
        else:  # Offering Tree (CID)
            # Build dynamic CID hierarchy map: each level has all levels below it as children
            hierarchy_map = {}
            for i, level in enumerate(CID_HIERARCHY_LEVELS[:-1]):  # Exclude last level (has no children)
                hierarchy_map[level] = CID_HIERARCHY_LEVELS[i+1:]  # All levels below current

            # Build dynamic column map from config
            column_map = {}
            for level in CID_HIERARCHY_LEVELS:
                col_name = CID_COLUMN_MAPPINGS["identifier"][level]
                column_map[level] = f'"{col_name}"'

        child_levels = hierarchy_map.get(hierarchy_level, [])
        if not child_levels:
            return None

        # Query to find child assessments
        parent_column = column_map[hierarchy_level]

        # Query child assessments - distinguish between direct and inherited assessments
        child_queries = []
        for child_level in child_levels:
            child_column = column_map[child_level]
            child_queries.append(f"""
                SELECT DISTINCT
                    {child_column} as CHILD_ID,
                    '{child_level}' as CHILD_LEVEL,
                    "ASSESSMENT_STATUS" as ASSESSMENT_STATUS,
                    "ASSESSED_BY" as ASSESSED_BY
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                WHERE {parent_column} = ?
                AND {child_column} IS NOT NULL
                AND "ASSESSMENT_STATUS" IN ('Direct', 'Updated', 'Inherited')
            """)

        combined_query = " UNION ALL ".join(child_queries)
        result = data_service.session.sql(combined_query, [identifier] * len(child_levels)).to_pandas()

        if result.empty:
            return None

        # Count directly assessed vs inherited
        directly_assessed = result[result['ASSESSMENT_STATUS'].isin(['Direct', 'Updated']) & result['ASSESSED_BY'].notna()]
        inherited_only = result[result['ASSESSMENT_STATUS'] == 'Inherited']

        # Return conflict information with breakdown
        return {
            'count': len(result),
            'directly_assessed_count': len(directly_assessed),
            'inherited_count': len(inherited_only),
            'levels': ', '.join(result['CHILD_LEVEL'].unique()),
            'identifiers': result['CHILD_ID'].tolist(),
            'directly_assessed_items': directly_assessed['CHILD_ID'].tolist() if not directly_assessed.empty else [],
            'inherited_items': inherited_only['CHILD_ID'].tolist() if not inherited_only.empty else []
        }

    except Exception as e:
        logger.error("Error checking for child assessments", exception=e, identifier=identifier, level=hierarchy_level)
        return None


def render_kpi_validation_interface(identifier: str, hierarchy_model: str, hierarchy_level: str,
                                   changes_df: pd.DataFrame, change_service) -> Tuple[Dict[str, Any], bool]:
    """
    Render KPI-focused validation interface with inline editing capabilities
    Returns: (kpi_changes_dict, has_validator_edits)
    """
    from config import KPI_FIELD_NAMES

    st.markdown("#### 🎯 KPI Assessment Validation")

    # Define the 8 individual KPI fields (exclude summary fields like KPIs_fulfilled, KPI_Ratio)
    INDIVIDUAL_KPI_FIELDS = [
        'KPI1_Design',
        'KPI2_Sourcing',
        'KPI3_Wastetolandfill',
        'KPI4_PackagingandLogistics',
        'KPI5_Efficiency',
        'KPI6_Lifetime',
        'KPI7_Takeback',
        'KPI8_Recycling'
    ]

    # Get current assessment data for this identifier
    data_service = st.session_state.get('data_service')
    if not data_service:
        st.error("Data service not available")
        return {}, False

    # Get current KPI values from the assessment table using the actual hierarchy_level from change log
    current_data = data_service.get_data(identifier, hierarchy_level, hierarchy_model)

    if current_data.empty:
        st.warning("⚠️ No current assessment data found. Showing changes only.")
        current_kpis = {kpi: None for kpi in INDIVIDUAL_KPI_FIELDS}
    else:
        current_row = current_data.iloc[0]
        current_kpis = {kpi: current_row.get(kpi) for kpi in INDIVIDUAL_KPI_FIELDS}

    # Filter to show only individual KPI changes (exclude summary fields)
    kpi_changes = changes_df[changes_df['FIELD_UPDATED'].isin(INDIVIDUAL_KPI_FIELDS)]

    # Count non-KPI changes but don't load them yet
    non_kpi_count = (~changes_df['FIELD_UPDATED'].str.startswith('KPI')).sum()

    # Calculate current and proposed assessment scores
    current_fulfilled = sum(1 for val in current_kpis.values()
                          if val == 1 or val == '1' or val is True or
                          (isinstance(val, str) and val.lower() == 'true'))
    current_ratio = current_fulfilled / 8.0
    current_score = current_ratio * 100

    # Calculate proposed score (current + pending changes)
    # IMPORTANT: kpi_changes is sorted by CHANGE_TIMESTAMP DESC, so newest changes come first.
    # We only want the most recent change per KPI field, so we skip if already set.
    proposed_kpis = current_kpis.copy()
    seen_fields = set()
    for _, change_row in kpi_changes.iterrows():
        field = change_row['FIELD_UPDATED']
        # Skip if we've already seen this field (keep only the newest value)
        if field in seen_fields:
            continue
        seen_fields.add(field)
        new_val = change_row['NEW_VALUE']
        # Convert to int if it's a KPI field
        if isinstance(new_val, (int, float)):
            proposed_kpis[field] = int(new_val)
        elif isinstance(new_val, str) and new_val.isdigit():
            proposed_kpis[field] = int(new_val)
        else:
            proposed_kpis[field] = new_val

    proposed_fulfilled = sum(1 for val in proposed_kpis.values()
                           if val == 1 or val == '1' or val is True or
                           (isinstance(val, str) and val.lower() == 'true'))
    proposed_ratio = proposed_fulfilled / 8.0
    proposed_score = proposed_ratio * 100

    # Show assessment score summary
    st.markdown("**Assessment Score Summary:**")
    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("Current Score", f"{current_score:.1f}%",
                 help=f"{current_fulfilled}/8 KPIs fulfilled")
        st.caption(f"✅ {current_fulfilled}/8 KPIs")

    with col2:
        score_delta = proposed_score - current_score
        st.metric("Proposed Score", f"{proposed_score:.1f}%",
                 delta=f"{score_delta:+.1f}%",
                 help=f"Score IF you approve these changes: {proposed_fulfilled}/8 KPIs fulfilled (currently {current_fulfilled}/8)")
        st.caption(f"✅ {proposed_fulfilled}/8 KPIs")

    with col3:
        if score_delta > 0:
            st.success(f"📈 Score improves by {score_delta:.1f}%")
        elif score_delta < 0:
            st.error(f"📉 Score decreases by {abs(score_delta):.1f}%")
        else:
            st.info("➡️ No score change")

    st.markdown("---")

    # Show KPI validation grid
    st.markdown("**Current KPI Status & Pending Changes:**")

    kpi_labels = {
        'KPI1_Design': '🎨 KPI 1: Design',
        'KPI2_Sourcing': '🌱 KPI 2: Sourcing',
        'KPI3_Wastetolandfill': '🗑️ KPI 3: Waste to Landfill',
        'KPI4_PackagingandLogistics': '📦 KPI 4: Packaging & Logistics',
        'KPI5_Efficiency': '⚡ KPI 5: Efficiency',
        'KPI6_Lifetime': '🔄 KPI 6: Lifetime',
        'KPI7_Takeback': '♻️ KPI 7: Takeback',
        'KPI8_Recycling': '🔄 KPI 8: Recycling'
    }

    # Track validator edits
    has_validator_edits = False
    validator_changes = {}

    # Initialize session state for KPI overrides
    override_state_key = f"kpi_overrides_{identifier}"
    if override_state_key not in st.session_state:
        st.session_state[override_state_key] = {}

    # Create KPI validation grid with narrower override column
    col1, col2, col3, col4 = st.columns([3, 2, 2, 2.5])

    with col1:
        st.write("**KPI**")
    with col2:
        st.write("**Current**")
    with col3:
        st.write("**Proposed**")
    with col4:
        st.write("**Action**")

    # Display each KPI
    for kpi_field, kpi_label in kpi_labels.items():
        col1, col2, col3, col4 = st.columns([3, 2, 2, 2.5])

        with col1:
            st.write(kpi_label)

        with col2:
            current_val = current_kpis.get(kpi_field, 'Not Set')
            if pd.isna(current_val) or current_val is None:
                current_val = 'Not Set'
            st.write(f"`{current_val}`")

        with col3:
            # Check if this KPI has pending changes
            kpi_change = kpi_changes[kpi_changes['FIELD_UPDATED'] == kpi_field]
            if not kpi_change.empty:
                proposed_val = kpi_change.iloc[0]['NEW_VALUE']
                submitted_by = kpi_change.iloc[0]['USER_EMAIL']
                st.write(f"`{proposed_val}`")
                st.caption(f"by {submitted_by}")
            else:
                st.write("_No changes_")

        with col4:
            if kpi_field in ['KPI1_Design', 'KPI2_Sourcing', 'KPI3_Wastetolandfill',
                           'KPI4_PackagingandLogistics', 'KPI5_Efficiency',
                           'KPI6_Lifetime', 'KPI7_Takeback', 'KPI8_Recycling']:
                # Check if this KPI is currently being overridden
                is_overriding = st.session_state[override_state_key].get(kpi_field, False)

                if not is_overriding:
                    # Show override button
                    if st.button("✏️ Override", key=f"btn_override_{kpi_field}_{identifier}",
                                use_container_width=True, type="secondary"):
                        st.session_state[override_state_key][kpi_field] = True
                        st.rerun()
                else:
                    # Show override dropdown and cancel button
                    override_key = f"validator_override_{kpi_field}_{identifier}"

                    col_select, col_cancel = st.columns([3, 1])
                    with col_select:
                        override_val = st.selectbox(
                            "Override",
                            options=['Not Fulfilled', 'Fulfilled'],
                            key=override_key,
                            label_visibility="collapsed"
                        )
                        # Use normalize_kpi_value for robust integer conversion
                        validator_changes[kpi_field] = normalize_kpi_value(override_val)
                        has_validator_edits = True

                    with col_cancel:
                        if st.button("✖️", key=f"cancel_override_{kpi_field}_{identifier}",
                                   help="Cancel override", use_container_width=True):
                            st.session_state[override_state_key][kpi_field] = False
                            st.rerun()

    # Calculate new assessment score if validator made changes
    if validator_changes:
        st.markdown("#### 📊 Updated Assessment Score")

        # Get final KPI values (current + proposed + validator overrides)
        final_kpis = current_kpis.copy()

        # Apply proposed changes (only the most recent per KPI field)
        seen_fields = set()
        for _, change_row in kpi_changes.iterrows():
            field = change_row['FIELD_UPDATED']
            if field in seen_fields:
                continue
            seen_fields.add(field)
            new_val = change_row['NEW_VALUE']
            final_kpis[field] = new_val

        # Apply validator overrides
        final_kpis.update(validator_changes)

        # Calculate new score using normalized values
        fulfilled_count = sum(1 for val in final_kpis.values() if normalize_kpi_value(val) == 1)
        new_ratio = fulfilled_count / 8.0
        new_score_percentage = new_ratio * 100

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("KPIs Fulfilled", f"{fulfilled_count}/8")
        with col2:
            st.metric("Assessment Ratio", f"{new_ratio:.2f}")
        with col3:
            st.metric("Score", f"{new_score_percentage:.1f}%")

        # Save validator changes to change log
        if st.button("💾 Apply Validator Changes", key=f"apply_changes_{identifier}"):
            current_user = st.session_state.get('username', 'Unknown Validator')

            for kpi_field, new_value in validator_changes.items():
                old_value = current_kpis.get(kpi_field, 'Not Set')

                change_service.add_change_to_log(
                    hierarchy_model=hierarchy_model,
                    hierarchy_level=hierarchy_level_from_model(hierarchy_model),
                    identifier=identifier,
                    field_updated=kpi_field,
                    old_value=old_value,
                    new_value=new_value,
                    user_comment=f"Validator override during validation process",
                    assessment_type="Validator Override"
                )

            st.success(f"✅ Applied {len(validator_changes)} validator changes to change log")
            st.rerun()

    # Lazy-load non-KPI changes only when user requests
    st.markdown("---")
    if non_kpi_count > 0:
        # Use button-based toggle to truly lazy-load content
        show_non_kpi_key = f"show_non_kpi_{identifier}"
        if show_non_kpi_key not in st.session_state:
            st.session_state[show_non_kpi_key] = False

        col1, col2 = st.columns([4, 1])
        with col1:
            st.markdown(f"### 📋 Non-KPI Field Changes ({non_kpi_count} fields)")
        with col2:
            if st.button(
                "🔽 Show Details" if not st.session_state[show_non_kpi_key] else "🔼 Hide Details",
                key=f"toggle_non_kpi_{identifier}",
                type="secondary"
            ):
                st.session_state[show_non_kpi_key] = not st.session_state[show_non_kpi_key]
                st.rerun()

        # Only load and display when user has clicked to show
        if st.session_state[show_non_kpi_key]:
            with st.spinner(f"Loading {non_kpi_count} non-KPI field changes..."):
                # Only filter and display when explicitly requested
                non_kpi_changes = changes_df[~changes_df['FIELD_UPDATED'].str.startswith('KPI')]

                st.markdown("**Detailed Field Changes:**")

                # Display each change with old → new value
                for idx, change_row in non_kpi_changes.iterrows():
                    field_name = change_row['FIELD_UPDATED']
                    old_value = change_row.get('OLD_VALUE', 'N/A')
                    new_value = change_row.get('NEW_VALUE', 'N/A')
                    user = change_row.get('USER_EMAIL', 'Unknown')
                    timestamp = change_row.get('CHANGE_TIMESTAMP', 'Unknown')
                    comment = change_row.get('USER_COMMENT', '')

                    # Format the display
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        st.markdown(f"**{field_name}**")
                        if old_value != new_value:
                            st.markdown(f"🔄 `{old_value}` → `{new_value}`")
                        else:
                            st.markdown(f"Value: `{new_value}`")
                        if comment:
                            st.caption(f"💬 {comment}")
                    with col2:
                        st.caption(f"👤 {user}")
                        st.caption(f"🕐 {timestamp}")

                    st.markdown("---")
        else:
            st.info("💡 Click 'Show Details' above to view all non-KPI field changes")

    return validator_changes, has_validator_edits


def hierarchy_level_from_model(hierarchy_model: str) -> str:
    """Get the appropriate hierarchy level based on the model"""
    if hierarchy_model == "Offering Tree (CID)":
        return "CID"
    else:
        return "GP ID"  # Default for GPID model


def render_validation_tab():
    """Render the enhanced validation/4-eye principle tab"""
    # Track absolute start time for full tab render (performance debugging)
    from time import time as get_time
    tab_render_absolute_start = get_time()

    st.header("🔍 Validation (4-Eye Principle)")

    # Show persistent MERGE errors if any (survives rerun)
    if 'merge_errors' in st.session_state and st.session_state.merge_errors:
        with st.expander("⚠️ Recent MERGE Errors", expanded=True):
            st.error(f"**{len(st.session_state.merge_errors)} identifier(s) failed to apply changes:**")
            for error_info in st.session_state.merge_errors[-10:]:  # Show last 10
                st.markdown(f"**{error_info['identifier']}** ({error_info['hierarchy']})")
                st.code(error_info['error'])
                st.caption(f"Time: {error_info['timestamp']}")
                st.markdown("---")

            if st.button("Clear Error Log"):
                st.session_state.merge_errors = []
                st.rerun()

    # Initialize change log service
    if 'change_log_service' not in st.session_state:
        session = get_active_session()
        st.session_state.change_log_service = ChangeLogService(session)

    change_service = st.session_state.change_log_service
    user_email = st.session_state.get('username', '')

    # LAZY LOAD: Get only user permissions on tab load (FAST - no heavy queries)
    # Divisions with pending changes loaded only when user clicks "Load Items"
    permissions_cache_key = f"validation_permissions_{user_email}"
    if permissions_cache_key not in st.session_state:
        st.session_state[permissions_cache_key] = change_service.get_user_permissions(user_email)
    scope = st.session_state[permissions_cache_key]

    # Compact summary at top - most important info only
    # Check admin status first (needed for summary call)
    from config import get_system_admins_from_db, SYSTEM_ADMINS
    if 'data_service' in st.session_state:
        admins = get_system_admins_from_db(st.session_state.data_service.session)
    else:
        admins = [admin.lower() for admin in SYSTEM_ADMINS]
    is_admin = user_email.lower() in admins

    # LAZY LOAD: Don't query database until user clicks "Load Items"
    # This makes the tab load instantly instead of waiting 10-30 seconds
    change_summary = None  # Will be loaded on-demand when needed

    # Admin-only debug section
    if is_admin:
        with st.expander("🔧 [ADMIN ONLY] Validation Scope Debug", expanded=False):
            st.json(scope)
            if st.button("🔄 Force Reload Validation Permissions", help="Clear cache and reload permissions"):
                if permissions_cache_key in st.session_state:
                    del st.session_state[permissions_cache_key]
                st.success("✅ Validation permissions cache cleared. Refreshing...")
                st.rerun()

    st.markdown("---")

    # Create pills for validation sections
    validation_options = [
        "🎯 Validate Items",
        "📁 Excel Files",
        "⚡ Quick Validation",
        "📜 Validation History",
        "📊 Statistics"
    ]

    selected_validation = st.pills(
        "Select Validation Section",
        validation_options,
        selection_mode="single",
        default="🎯 Validate Items",
        key="validation_pill_selector"
    )

    # Update session state when selection changes
    if selected_validation:
        st.session_state.active_validation_section = selected_validation

    st.markdown("---")

    # Render the selected section
    if selected_validation == "🎯 Validate Items":
        # Store absolute start time in session state for performance tracking
        st.session_state.tab_render_absolute_start = tab_render_absolute_start
        render_enhanced_validation_tab(change_service, scope, user_email, is_admin, change_summary)
    elif selected_validation == "📁 Excel Files":
        render_excel_files_validation_tab(change_service, scope, user_email, is_admin)
    elif selected_validation == "⚡ Quick Validation":
        render_quick_validation_tab(change_service, scope, user_email, is_admin)
    elif selected_validation == "📜 Validation History":
        render_validation_history(change_service)
    elif selected_validation == "📊 Statistics":
        render_validation_stats(change_service)


def render_access_scope_detailed(scope, change_service):
    """Display detailed user validation access scope (for expander)"""

    # Debug information for user identification (ADMIN ONLY)
    # Use effective_is_admin to respect test mode
    effective_is_admin = st.session_state.get('effective_is_admin', False)
    current_user = st.session_state.get('username', 'Unknown')

    if effective_is_admin:
        with st.expander("🔧 Debug Info - Current User & Permissions"):
            st.write(f"**Current Username:** `{current_user}`")
            st.write(f"**Access Level:** `{scope['access_level']}`")
            st.write(f"**Can Validate:** `{scope['can_validate']}`")

            if 'business_area' in scope and scope['business_area']:
                st.write(f"**Business Area:** `{scope['business_area']}`")

            if 'allowed_divisions' in scope and scope['allowed_divisions']:
                st.write(f"**Allowed Divisions:** `{', '.join(scope['allowed_divisions'])}`")

            st.write("**Active Validators (from database):**")
            try:
                validators_query = """
                SELECT APPROVER_NAME, APPROVER_EMAIL, BUSINESS_AREA, DIVISION
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
                WHERE IS_ACTIVE = TRUE
                ORDER BY APPROVER_NAME
                """
                validators_df = change_service.session.sql(validators_query).to_pandas()
                if not validators_df.empty:
                    st.dataframe(validators_df, use_container_width=True, hide_index=True)
                else:
                    st.info("No active validators in database. Using config fallback.")
            except Exception as e:
                st.warning(f"Could not load validators from database: {e}")

            # Additional debug: Check what's in the change log
            if st.button("🔍 Debug: Check Change Log Data"):
                try:
                    # First, check what columns exist in the assessment table
                    st.write("**Assessment Table Columns:**")
                    columns_query = """
                    SELECT COLUMN_NAME
                    FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_NAME = 'T_CIRCULARITY_ASSESSMENTS'
                    AND TABLE_SCHEMA = 'PERSISTENT_CIRCULARITY'
                    ORDER BY ORDINAL_POSITION
                    """
                    columns_df = change_service.session.sql(columns_query).to_pandas()
                    st.dataframe(columns_df, use_container_width=True)

                    # Check sample data from assessment table
                    st.write("**Sample Assessment Table Data (first 3 rows):**")
                    st.caption("📊 Data Source: T_CIRCULARITY_ASSESSMENTS (direct table access)")
                    sample_query = """
                    SELECT TOP 3 *
                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                    """
                    sample_df = change_service.session.sql(sample_query).to_pandas()
                    st.dataframe(sample_df, use_container_width=True)

                    # Check change log data
                    st.write("**Sample Change Log Data:**")
                    debug_query = """
                    SELECT TOP 5
                        cl.IDENTIFIER,
                        cl.HIERARCHY_MODEL,
                        cl.HIERARCHY_LEVEL
                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
                    WHERE cl.IS_VALIDATED IS NULL
                    """
                    debug_df = change_service.session.sql(debug_query).to_pandas()
                    st.dataframe(debug_df, use_container_width=True)
                except Exception as e:
                    st.error(f"Debug query failed: {str(e)}")

    # Removed duplicate metrics - these are already shown at the top level
    if not scope['can_validate']:
        st.warning("⚠️ You don't have permission to validate changes. This page is read-only for you.")
        st.info("💡 Contact your system administrator if you need validation access.")


def render_enhanced_summary_metrics(summary: Dict[str, int]):
    """Display enhanced summary metrics showing assessments vs fields breakdown"""
    st.markdown("### 📊 Validation Queue Overview")

    # Show only the 4 main KPIs
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        pending_assessments = summary.get('pending_assessments', 0)
        pending_fields = summary.get('pending', 0)
        st.metric(
            "🕐 Pending Assessments",
            pending_assessments,
            delta=f"↑ {pending_fields} fields",
            help="Unique assessments waiting for validation and total field changes"
        )

    with col2:
        approved_assessments = summary.get('approved_assessments', 0)
        approved_fields = summary.get('approved', 0)
        st.metric(
            "✅ Approved Assessments",
            approved_assessments,
            delta=f"↑ {approved_fields} fields",
            help="Assessments that have been approved and total approved field changes"
        )

    with col3:
        rejected_assessments = summary.get('rejected_assessments', 0)
        rejected_fields = summary.get('rejected', 0)
        st.metric(
            "❌ Rejected Assessments",
            rejected_assessments,
            delta=f"↑ {rejected_fields} fields",
            help="Assessments that have been rejected and total rejected field changes"
        )

    with col4:
        applied_assessments = summary.get('applied_assessments', 0)
        applied_fields = summary.get('applied', 0)
        st.metric(
            "✔️ Applied to Database",
            applied_assessments,
            delta=f"↑ {applied_fields} fields",
            help="Approved changes that have been applied to the main database"
        )


def render_division_summary(scope):
    """Display summary of pending assessments by division"""
    if not scope['divisions_with_pending']:
        st.info("📋 No pending validations across any divisions")
        return

    st.markdown("### 📊 Pending Assessments by Division")

    # Create a nice display of divisions
    divisions_data = scope['divisions_with_pending']

    # Create columns for division cards
    cols = st.columns(min(len(divisions_data), 4))

    for idx, division_info in enumerate(divisions_data):
        col_idx = idx % 4
        with cols[col_idx]:
            division_name = division_info['DIVISION']
            pending_count = division_info['PENDING_COUNT']

            # Create a card-like display
            st.markdown(f"""
            <div style="
                background: linear-gradient(135deg, #e3f2fd22, #e3f2fd11);
                border: 2px solid #2196f3;
                border-radius: 10px;
                padding: 15px;
                margin: 5px 0;
                text-align: center;
            ">
                <h5 style="margin: 0; color: #1976d2;">{division_name}</h5>
                <h3 style="margin: 5px 0; color: #2196f3;">{pending_count}</h3>
                <small>assessments pending</small>
            </div>
            """, unsafe_allow_html=True)


def render_enhanced_validation_tab(change_service: ChangeLogService, scope: dict, user_email: str, is_admin: bool, change_summary: Dict[str, int]):
    """Render the enhanced validation tab with item selection"""
    # Track total page render time (for performance debugging)
    from time import time as get_time
    page_render_start = get_time()

    st.subheader("🎯 Select Assessments for Validation")

    if not scope['can_validate']:
        st.warning("⚠️ Read-only access - You cannot validate changes")
        return

    # LAZY LOAD: Don't show summary metrics until items are loaded
    # This avoids slow database query on tab open
    if change_summary:
        render_enhanced_summary_metrics(change_summary)
        st.markdown("---")

        # Get total pending for loading estimation
        total_pending = change_summary.get('pending_assessments', 0)

        # Show info about total pending
        if total_pending > 20:
            st.info(f"📋 There are **{total_pending} assessments** awaiting validation. "
                    f"Loading is limited to max 1000 items at a time for performance.")
    else:
        # Show helpful message before loading
        st.info("👆 Select your filters below, then click **'📥 Load Items'** to see pending assessments for validation.")

    # Filters section
    st.markdown("### 🔍 Filter Options")

    # Load divisions on initial tab render (FAST query - optimized with CTE-based UNPIVOT)
    divisions_cache_key = f"validation_divisions_{user_email}"
    if divisions_cache_key not in st.session_state:
        with st.spinner("🔄 Loading divisions..."):
            divisions_result = change_service.get_divisions_with_pending(user_email, scope)
            st.session_state[divisions_cache_key] = divisions_result.get('divisions_with_pending', [])

    # Show filters with divisions populated
    col1, col2, col3 = st.columns(3)

    with col1:
        # Division filter - always available
        divisions_with_pending = st.session_state[divisions_cache_key]
        division_options = ["All Divisions"] + [div['DIVISION'] for div in divisions_with_pending]
        selected_division = st.selectbox(
            "🏢 Filter by Division",
            options=division_options,
            help="Filter items by division to focus your validation work."
        )

    with col2:
        # Item limit
        limit_options = [10, 20, 50, 100, 200, 500, 1000]
        selected_limit = st.selectbox(
            "📊 Items to Load from Database",
            options=limit_options,
            index=0,  # Default to 10
            help="⚠️ Loads ALL items from database at once (may take longer for large datasets). Pagination only affects display. Start with 20-50 for best performance."
        )

    with col3:
        # Sort order
        sort_order = st.selectbox(
            "📅 Sort by Date",
            options=["Newest First", "Oldest First"],
            index=0,
            help="Sort items by upload/change date"
        )

    filter_division = None if selected_division == "All Divisions" else selected_division
    item_limit = None if selected_limit == "All" else int(selected_limit)

    # Initialize session state for item viewing
    if 'validation_selected_identifier' not in st.session_state:
        st.session_state.validation_selected_identifier = None

    # Check if we're viewing a specific item's details
    viewing_item_details = st.session_state.validation_selected_identifier is not None

    # If viewing item details, show "Back to List" button and skip list loading
    if viewing_item_details:
        if st.button("⬅️ Back to List", type="secondary"):
            st.session_state.validation_selected_identifier = None
            st.session_state.validation_selected_hierarchy = None
            st.session_state.validation_selected_item_info = None
            st.rerun()

        # Get the cached item info to avoid reloading the list
        if 'validation_selected_item_info' in st.session_state:
            selected_item_info = st.session_state.validation_selected_item_info

            # Show item header
            st.markdown("### 📝 Validating Item")
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                st.metric("Identifier", selected_item_info['IDENTIFIER'])
            with col2:
                st.metric("Level", selected_item_info['HIERARCHY_LEVEL'])
            with col3:
                st.metric("Division", selected_item_info['DIVISION'])
            with col4:
                st.metric("Changes", selected_item_info['PENDING_CHANGES'])

            st.markdown("---")

            # Render item validation details
            try:
                render_item_validation_details(
                    change_service,
                    st.session_state.validation_selected_identifier,
                    st.session_state.validation_selected_hierarchy,
                    pd.Series(selected_item_info)
                )
            except Exception as e:
                st.error(f"❌ Error loading validation details: {str(e)}")
                logger.error("Validation details load error", exception=e,
                           identifier=st.session_state.validation_selected_identifier)
        return  # Exit early - don't load the list

    # Load button (only show if not viewing item details)
    col1, col2 = st.columns([1, 4])
    with col1:
        load_button = st.button(
            "📥 Load Items",
            type="primary",
            use_container_width=True,
            help="Load pending items from database. Manual loading prevents performance issues with large validation queues."
        )
    with col2:
        refresh_button = st.button("🔄 Refresh Data", key="refresh_items", help="Clear cache and reload")

    # Initialize items_loaded flag
    if 'validation_items_loaded' not in st.session_state:
        st.session_state.validation_items_loaded = False

    # Clear cache on refresh
    current_user = st.session_state.get('username', '')
    sort_oldest_first = (sort_order == "Oldest First")
    items_cache_key = f"validation_items_{current_user}_{filter_division}_{item_limit}_{sort_order}"

    if refresh_button:
        # Clear ALL caches: session state AND Streamlit cache_data
        # 1. Clear session state caches
        keys_to_clear = [k for k in st.session_state.keys() if k.startswith('validation_items_') or k.startswith('validation_divisions_') or k.startswith('validation_permissions_')]
        for key in keys_to_clear:
            del st.session_state[key]
        st.session_state.validation_items_loaded = False

        # 2. Clear Streamlit cache_data (clears the 5-min cached get_change_summary)
        st.cache_data.clear()

        st.success("✅ All caches cleared - data refreshed!")
        st.rerun()

    # Load items only when button is clicked or already loaded
    items_df = pd.DataFrame()

    if load_button or st.session_state.validation_items_loaded:
        st.session_state.validation_items_loaded = True

        # Check cache first
        cache_timestamp_key = f"{items_cache_key}_timestamp"
        import time
        current_time = time.time()

        if (items_cache_key in st.session_state and
            cache_timestamp_key in st.session_state and
            (current_time - st.session_state[cache_timestamp_key]) < 300):  # 5 minute cache
            # Use cached data
            items_df = st.session_state[items_cache_key]
        else:
            # FAST LOAD: Use lightweight query without score calculation
            # Use spinner for better UX during blocking query
            start_time = time.time()
            timings = {}  # Track timing breakdown for admin debug

            with st.spinner(f"🔄 Loading up to {item_limit} unvalidated assessments from T_CIRCULARITY_CHANGE_LOG + RLS views..."):
                query_start = time.time()
                items_df = change_service.get_items_pending_validation_fast(
                    filter_division,
                    current_user,
                    limit=item_limit,
                    sort_oldest_first=sort_oldest_first
                )
                timings['main_query'] = time.time() - query_start

                # Calculate proposed scores for loaded items (fast for 10-50 items)
                if not items_df.empty:
                    score_calc_start = time.time()
                    proposed_scores_df = change_service.calculate_proposed_scores(
                        items_df['IDENTIFIER'].tolist(),
                        items_df['HIERARCHY_MODEL'].tolist()
                    )
                    timings['score_calculation'] = time.time() - score_calc_start

                    # Merge proposed scores into items_df
                    if not proposed_scores_df.empty:
                        items_df = items_df.merge(
                            proposed_scores_df[['IDENTIFIER', 'HIERARCHY_MODEL', 'PROPOSED_SCORE']],
                            on=['IDENTIFIER', 'HIERARCHY_MODEL'],
                            how='left'
                        )

                    # Fill missing proposed scores with current score (no KPI changes pending)
                    if 'PROPOSED_SCORE' in items_df.columns:
                        items_df['PROPOSED_SCORE'] = items_df['PROPOSED_SCORE'].fillna(items_df['CURRENT_SCORE'])
                    else:
                        items_df['PROPOSED_SCORE'] = items_df['CURRENT_SCORE']

            elapsed = time.time() - start_time

            # Show timing with performance indicator
            if elapsed < 3:
                perf_icon = "⚡"
                perf_msg = "Fast"
            elif elapsed < 10:
                perf_icon = "✅"
                perf_msg = "Good"
            elif elapsed < 30:
                perf_icon = "⚠️"
                perf_msg = "Slow"
            else:
                perf_icon = "❌"
                perf_msg = "Very Slow"

            st.success(f"{perf_icon} Loaded {len(items_df)} assessment(s) in {elapsed:.1f}s ({perf_msg})")

            # Admin-only timing breakdown
            if is_admin:
                with st.expander("🔧 [ADMIN ONLY] Load Performance Details", expanded=False):
                    st.write(f"**Total load time:** {elapsed:.2f}s")
                    st.write(f"**Main query time:** {timings.get('main_query', 0):.2f}s")
                    st.write(f"**Score calculation time:** {timings.get('score_calculation', 0):.2f}s")
                    st.write(f"**Items loaded:** {len(items_df)}")
                    st.write(f"**Average time per item:** {(elapsed / max(len(items_df), 1)):.3f}s")
                    st.write(f"**Division filter:** {filter_division if filter_division else 'All'}")
                    st.write(f"**Item limit:** {item_limit}")

                    # Performance recommendations
                    if elapsed > 10:
                        st.warning("⚠️ **Slow query detected (>10s)**")
                        st.write("**Possible causes:**")
                        st.write("- Large number of pending changes in changelog")
                        st.write("- RLS function calls on large assessment table")
                        st.write("- Complex UNION ALL with 14 hierarchy levels")
                        st.write("**Recommendations:**")
                        st.write("- Use division filter to reduce rows scanned")
                        st.write("- Lower item limit (10-20 items loads faster)")
                        st.write("- Check debug output below for CTE row counts")

            time.sleep(0.5)  # Brief pause to show completion

            st.session_state[items_cache_key] = items_df
            # Set timestamp AFTER query completes so cache duration starts from completion, not from rerun start
            st.session_state[cache_timestamp_key] = time.time()

        # Show data source info
        unknown_count = len(items_df[items_df['DIVISION'] == 'Unknown']) if not items_df.empty else 0
        division_warning = f" | ⚠️ {unknown_count} with Unknown division" if unknown_count > 0 else ""
        st.caption(f"📊 Loaded {len(items_df)} items with Current → Proposed scores | T_CIRCULARITY_CHANGE_LOG + V_CIRCULARITY_ASSESSMENTS_WITH_RLS | ⚡ Optimized query with pre-filtering{division_warning}")

        # Admin-only: Show debug column summary if present
        if is_admin and not items_df.empty and 'DEBUG_HAS_ASSESSMENT_MATCH' in items_df.columns:
            with st.expander("🔧 [ADMIN ONLY] Division Debug Summary", expanded=False):
                total = len(items_df)
                unknown = len(items_df[items_df['DIVISION'] == 'Unknown'])
                no_match = len(items_df[items_df['DEBUG_HAS_ASSESSMENT_MATCH'] == False])

                st.write(f"**Total items:** {total}")
                st.write(f"**Unknown division:** {unknown} ({(unknown/total*100):.1f}%)")
                st.write(f"**No assessment match:** {no_match} ({(no_match/total*100):.1f}%)")

                if unknown > 0:
                    st.warning(f"⚠️ {unknown} items showing 'Unknown' division")
                    st.write("**Common causes:**")
                    st.write("- New manual entries not yet in assessment table")
                    st.write("- HIERARCHY_MODEL/LEVEL mismatch between changelog and assessment")
                    st.write("- Identifier not found in assessment table")
                    st.write("")
                    st.write("**To investigate:** Check debug output in 'Query Performance & Results' expander below")
    else:
        st.info("👆 Click **'Load Items'** above to display pending assessments for validation")
        return

    if items_df.empty:
        division_text = f" in {selected_division}" if filter_division else ""
        st.info(f"📋 No items pending validation{division_text}")
        return

    # Sort order is now applied in the database query (ORDER BY LATEST_CHANGE ASC/DESC)
    # This ensures correct results when using LIMIT (e.g., get 10 oldest vs 10 newest)
    # Reset index for consistent iteration order
    items_df = items_df.reset_index(drop=True)

    # Display header with item count
    total_items = len(items_df)
    st.markdown("### 📝 Assessments Awaiting Validation")
    st.markdown(f"*Found {total_items} item(s)*")

    # Use all items (no pagination - data is already filtered)
    items_df_page = items_df

    # Store all identifiers in session state for Select All callback
    st.session_state.current_page_identifiers = set(items_df_page['IDENTIFIER'].tolist())
    # Store list of (idx, identifier) pairs for checkbox widget key updates
    st.session_state.current_page_identifiers_list = [
        (idx, identifier) for idx, identifier in items_df_page['IDENTIFIER'].items()
    ]

    # Check for batch uploads (items with same FILE_PATH and ASSESSMENT_TYPE='Excel Upload')
    # IMPORTANT: Query database for FULL batch info, not just loaded items
    batch_count_start = time.time()
    batch_groups = {}
    batch_full_counts = {}  # Track true count in database vs loaded count
    batch_query_count = 0

    if 'FILE_PATH' in items_df.columns and 'ASSESSMENT_TYPE' in items_df.columns:
        # Filter to only Excel Upload items from loaded data
        excel_items = items_df[items_df['ASSESSMENT_TYPE'] == 'Excel Upload']

        # Filter out NULL and 'None' folder items (not real batch uploads)
        valid_file_paths = excel_items['FILE_PATH'].dropna()
        valid_file_paths = valid_file_paths[valid_file_paths.str.lower() != 'none']

        # For each unique file path, query database for TOTAL items (not just loaded)
        for file_path in valid_file_paths.unique():
            # Get loaded items for this file
            loaded_items = excel_items[excel_items['FILE_PATH'] == file_path]

            # Query database for FULL count of items with this FILE_PATH
            count_query = """
            SELECT COUNT(DISTINCT cl.IDENTIFIER) as TOTAL_ITEMS
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            WHERE cl.FILE_PATH = ?
            AND (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
            AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
            """

            try:
                batch_query_count += 1
                count_result = change_service.session.sql(count_query, [file_path]).to_pandas()
                total_items_in_file = count_result.iloc[0]['TOTAL_ITEMS'] if not count_result.empty else len(loaded_items)
            except:
                # Fallback to loaded count if query fails
                total_items_in_file = len(loaded_items)

            if total_items_in_file >= 2:  # Only consider as batch if 2+ items
                batch_groups[file_path] = loaded_items
                batch_full_counts[file_path] = {
                    'loaded': len(loaded_items),
                    'total': total_items_in_file
                }

    batch_count_elapsed = time.time() - batch_count_start

    # Debug info for admins (help troubleshoot batch detection)
    effective_is_admin = st.session_state.get('effective_is_admin', False)
    if effective_is_admin:
        # Add batch counting timing to debug output
        if batch_query_count > 0:
            st.info(f"⏱️ Batch file counting: {batch_count_elapsed:.2f}s ({batch_query_count} queries, avg {(batch_count_elapsed/batch_query_count):.2f}s per query)")

    if effective_is_admin:
        with st.expander("🔍 Debug: Source Type Analysis (Admin Only)", expanded=False):
            st.markdown("**FILE_PATH Grouping:**")
            if 'FILE_PATH' in items_df.columns:
                unique_files = items_df['FILE_PATH'].dropna().unique()
                if len(unique_files) > 0:
                    for file_path in unique_files:
                        matching_items = items_df[items_df['FILE_PATH'] == file_path]
                        count = len(matching_items)
                        batch_status = "✅ Batch" if count > 1 else "📄 Single"
                        st.write(f"{batch_status} `{file_path}` ({count} items)")

                        # Show identifiers in this group
                        identifiers = matching_items['IDENTIFIER'].tolist()
                        st.caption(f"   Items: {', '.join(identifiers)}")
                else:
                    st.info("No FILE_PATH values found")
            else:
                st.warning("FILE_PATH column not in data")

            st.markdown("---")
            st.markdown("**ASSESSMENT_TYPE Distribution:**")
            if 'ASSESSMENT_TYPE' in items_df.columns:
                type_counts = items_df['ASSESSMENT_TYPE'].value_counts()
                for assessment_type, count in type_counts.items():
                    st.write(f"• **{assessment_type}**: {count} items")
            else:
                st.warning("ASSESSMENT_TYPE column not in data")

            st.markdown("---")
            st.markdown("**Per-Item Details:**")
            debug_df = items_df[['IDENTIFIER', 'ASSESSMENT_TYPE', 'FILE_PATH']].copy()
            st.dataframe(debug_df, use_container_width=True, hide_index=True)

    # Show batch validation option if batches exist
    if batch_groups:
        st.markdown("---")
        st.success(f"🗂️ **{len(batch_groups)} Batch Upload(s) Detected** - Approve/reject multiple items at once below")
        st.markdown("#### 🗂️ Batch Validation Options")

        for file_path, batch_items in batch_groups.items():
            counts = batch_full_counts.get(file_path, {'loaded': len(batch_items), 'total': len(batch_items)})
            total_in_db = counts['total']
            loaded_count = counts['loaded']

            # Show warning if not all items loaded
            count_display = f"{total_in_db} items"
            if loaded_count < total_in_db:
                count_display = f"{total_in_db} items total, {loaded_count} loaded"

            # Track expander state - keep it open when form is showing
            expander_key = f"expander_{file_path}"
            batch_action_key = f"file_batch_action_{file_path}"
            is_form_showing = st.session_state.get(batch_action_key, None) is not None
            expanded_state = st.session_state.get(expander_key, False) or is_form_showing

            with st.expander(f"📁 **{file_path}** ({count_display})", expanded=expanded_state):
                if loaded_count < total_in_db:
                    st.warning(f"⚠️ This file has **{total_in_db} total items** but only **{loaded_count} are loaded**. Batch approval will process **ALL {total_in_db} items** from database.")

                st.write(f"**Items in this batch (showing {loaded_count} of {total_in_db}):**")
                for idx, item in batch_items.iterrows():
                    st.write(f"  • {item['IDENTIFIER']} ({item['PENDING_CHANGES']} changes)")

                st.markdown("---")

                # Batch validation options
                # Check if a batch action is pending for this file (batch_action_key defined above)
                show_form = st.session_state.get(batch_action_key, None)

                if show_form:
                    # Show comment form for this batch
                    action_mode = st.session_state.get(f"{batch_action_key}_mode", 'approve')
                    action_label = "Approval" if action_mode == 'approve' else "Rejection"

                    # Debug: Show form mode
                    if effective_is_admin:
                        st.write(f"🔧 [DEBUG FILE BATCH] Showing {action_label.lower()} form for {len(batch_items)} items from {file_path}")

                    with st.form(key=f"file_batch_form_{file_path}"):
                        st.markdown(f"**{action_label} Comment for {total_in_db} items**")
                        batch_comment = st.text_area(
                            f"Batch {action_label} Comment (required)",
                            value=f"Batch {action_label.lower()}: {file_path}",
                            help=f"This comment will be applied to ALL {total_in_db} items in this batch (from database, not just loaded items)"
                        )

                        col_submit, col_cancel = st.columns(2)
                        with col_submit:
                            submitted = st.form_submit_button(
                                f"Confirm {action_label}",
                                type="primary" if action_mode == 'approve' else "secondary",
                                use_container_width=True
                            )
                        with col_cancel:
                            cancelled = st.form_submit_button("Cancel", use_container_width=True)

                        if cancelled:
                            if effective_is_admin:
                                st.write(f"🔧 [DEBUG FILE BATCH] Cancelled {action_label.lower()} action for {file_path}")
                            st.session_state[batch_action_key] = None
                            st.session_state[f"{batch_action_key}_mode"] = None
                            st.session_state[expander_key] = False  # Allow expander to collapse
                            st.rerun()

                        if submitted:
                            if not batch_comment or len(batch_comment.strip()) < 10:
                                st.error("⚠️ Comment must be at least 10 characters. Please provide a meaningful comment and click 'Confirm Approval' again.")
                                st.stop()
                            else:
                                # Process batch validation
                                is_approved = (action_mode == 'approve')

                                # CRITICAL: Query database for ALL items with this FILE_PATH, not just loaded items
                                all_items_query = """
                                SELECT DISTINCT
                                    cl.IDENTIFIER,
                                    cl.HIERARCHY_MODEL,
                                    cl.HIERARCHY_LEVEL
                                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
                                WHERE cl.FILE_PATH = ?
                                AND (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
                                AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
                                """

                                all_batch_items = change_service.session.sql(all_items_query, [file_path]).to_pandas()
                                total_to_process = len(all_batch_items)

                                if effective_is_admin:
                                    st.write(f"🔧 [DEBUG FILE BATCH] Processing {action_label.lower()} for {total_to_process} items (queried from database)")
                                    st.write(f"🔧 [DEBUG FILE BATCH] Comment: {batch_comment}")
                                    st.write(f"🔧 [DEBUG FILE BATCH] Mode: {'Approve' if is_approved else 'Reject'}")

                                # Create progress UI elements
                                progress_bar = st.progress(0)
                                status_text = st.empty()

                                start_time = time.time()

                                # PHASE 1: Collect all change_ids for entire batch in ONE query (super fast!)
                                status_text.info(f"📋 Step 1/2: Collecting changes for all {total_to_process} items in batch...")
                                progress_bar.progress(0.1)

                                # Get ALL pending changes for these identifiers
                                # IMPORTANT: Include Auto Assessment changes (FILE_PATH = NULL) for same identifiers
                                identifiers_in_batch = all_batch_items['IDENTIFIER'].tolist()

                                if len(identifiers_in_batch) == 0:
                                    st.error("❌ No identifiers found in batch")
                                    continue

                                # Build IN clause safely
                                placeholders = ', '.join(['?' for _ in identifiers_in_batch])

                                all_changes_query = f"""
                                SELECT
                                    CHANGE_ID,
                                    IDENTIFIER,
                                    HIERARCHY_MODEL,
                                    ASSESSMENT_TYPE,
                                    FILE_PATH
                                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
                                WHERE IDENTIFIER IN ({placeholders})
                                AND IS_VALIDATED IS NULL
                                AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
                                """

                                all_changes_df = change_service.session.sql(all_changes_query, identifiers_in_batch).to_pandas()

                                if effective_is_admin:
                                    st.write(f"🔧 [DEBUG FILE BATCH] Single query returned {len(all_changes_df)} total changes")
                                    # Show breakdown by assessment type
                                    if 'ASSESSMENT_TYPE' in all_changes_df.columns:
                                        type_counts = all_changes_df['ASSESSMENT_TYPE'].value_counts().to_dict()
                                        st.write(f"🔧 [DEBUG FILE BATCH] Breakdown: {type_counts}")
                                        st.write(f"🔧 [DEBUG FILE BATCH] This includes Excel Upload changes AND Auto Assessment KPI changes")

                                # Extract change_ids and build item map
                                all_change_ids = all_changes_df['CHANGE_ID'].tolist()
                                item_change_map = all_changes_df.groupby('IDENTIFIER').size().to_dict()

                                total_changes = len(all_change_ids)
                                collection_time = time.time() - start_time

                                if effective_is_admin:
                                    st.write(f"🔧 [DEBUG FILE BATCH] Collected {total_changes} changes from {len(item_change_map)} items in {collection_time:.1f}s")
                                    st.write(f"🔧 [DEBUG FILE BATCH] Performance: {total_changes/collection_time:.0f} changes/second (collection)")

                                # PHASE 2: Validate all changes in ONE batch operation
                                # Note: For large batches, this includes merging changes into main table (slow)
                                if total_changes > 5000:
                                    status_text.info(f"✅ Step 2/2: Applying {total_changes} changes to main table... (this may take 15-30 seconds)")
                                else:
                                    status_text.info(f"✅ Step 2/2: Applying {total_changes} changes in batch...")
                                progress_bar.progress(0.5)

                                batch_start = time.time()

                                if total_changes > 0:
                                    if change_service.validate_changes(all_change_ids, is_approved, batch_comment):
                                        success_count = len(item_change_map)
                                        failed_items = []
                                        if effective_is_admin:
                                            st.write(f"🔧 [DEBUG FILE BATCH] ✅ Successfully validated all {total_changes} changes")
                                    else:
                                        success_count = 0
                                        failed_items = list(item_change_map.keys())
                                        if effective_is_admin:
                                            st.write(f"🔧 [DEBUG FILE BATCH] ❌ Batch validation failed")
                                else:
                                    success_count = 0
                                    failed_items = list(all_batch_items['IDENTIFIER'].tolist())
                                    if effective_is_admin:
                                        st.write(f"🔧 [DEBUG FILE BATCH] ⚠️ No changes found for any items")

                                batch_time = time.time() - batch_start
                                total_time = time.time() - start_time

                                progress_bar.progress(1.0)

                                if effective_is_admin:
                                    st.write(f"🔧 [DEBUG FILE BATCH] Batch validation took {batch_time:.1f}s (total: {total_time:.1f}s)")
                                    st.write(f"🔧 [DEBUG FILE BATCH] Performance: {total_changes/total_time:.0f} changes/second")

                                # Clear progress UI after completion
                                time.sleep(0.5)  # Brief pause to show 100% completion
                                progress_bar.empty()
                                status_text.empty()

                                # Show results
                                if effective_is_admin:
                                    st.write(f"🔧 [DEBUG FILE BATCH] Batch complete: {success_count} successful, {len(failed_items)} failed")

                                if success_count == total_to_process:
                                    st.success(f"✅ Successfully {action_label.lower()}ed all {success_count} items in batch!")
                                    if is_approved:
                                        st.balloons()
                                    st.info("💡 Refreshing list to show updated data...")
                                elif success_count > 0:
                                    st.warning(f"⚠️ {action_label}ed {success_count}/{total_to_process} items. Failed: {', '.join(failed_items)}")
                                    st.info("💡 Refreshing list to show updated data...")
                                else:
                                    st.error(f"❌ Failed to {action_label.lower()} any items")
                                    if effective_is_admin:
                                        st.write(f"🔧 [DEBUG FILE BATCH] Failed items: {failed_items}")

                                # Clear session state and caches
                                st.session_state[batch_action_key] = None
                                st.session_state[f"{batch_action_key}_mode"] = None
                                st.session_state[expander_key] = False  # Allow expander to collapse after completion

                                # Clear ONLY validation-related caches (faster than clearing ALL caches)
                                # Clear scope cache
                                scope_cache_key = f"validation_scope_{user_email}"
                                if scope_cache_key in st.session_state:
                                    del st.session_state[scope_cache_key]

                                # Clear ALL item cache keys
                                keys_to_clear = [k for k in st.session_state.keys() if k.startswith('validation_items_')]
                                for key in keys_to_clear:
                                    del st.session_state[key]

                                # Mark items as needing reload
                                st.session_state.validation_items_loaded = False

                                # Let user see success message and balloons before refreshing
                                if success_count > 0:
                                    time.sleep(2.5)  # 2.5 second delay to see balloons and success message

                                # Rerun to show updated list (cache cleared, will reload fresh data)
                                st.rerun()
                else:
                    # Show action buttons
                    col1, col2 = st.columns(2)
                    with col1:
                        if st.button(f"✅ Approve All {total_in_db} Items",
                                   key=f"batch_approve_{file_path}",
                                   type="primary",
                                   use_container_width=True):
                            st.session_state[batch_action_key] = True
                            st.session_state[f"{batch_action_key}_mode"] = 'approve'
                            st.session_state[expander_key] = True  # Keep expander open
                            st.rerun()

                    with col2:
                        if st.button(f"❌ Reject All {total_in_db} Items",
                                   key=f"batch_reject_{file_path}",
                                   use_container_width=True):
                            st.session_state[batch_action_key] = True
                            st.session_state[f"{batch_action_key}_mode"] = 'reject'
                            st.session_state[expander_key] = True  # Keep expander open
                            st.rerun()

        st.markdown("---")
        st.markdown("#### 📋 Individual Item Validation")

    # Configure columns for the items table
    column_config = {
        'IDENTIFIER': st.column_config.TextColumn('Item ID', width="medium"),
        'HIERARCHY_MODEL': st.column_config.TextColumn('Hierarchy', width="medium"),
        'HIERARCHY_LEVEL': st.column_config.TextColumn('Level', width="small"),
        'DIVISION': st.column_config.TextColumn('Division', width="medium"),
        'CURRENT_SCORE': st.column_config.NumberColumn('Current Score %', width="small", format="%.1f"),
        'PROPOSED_SCORE': st.column_config.NumberColumn('Proposed Score %', width="small", format="%.1f"),
        'PENDING_CHANGES': st.column_config.NumberColumn('Changes', width="small"),
        'LATEST_CHANGE': st.column_config.DatetimeColumn('Latest Submission', width="medium", format="DD/MM/YYYY HH:mm"),
        'SUBMITTED_BY': st.column_config.TextColumn('Submitted By', width="large")
    }

    # Initialize session state for selected items
    if 'validation_selected_items' not in st.session_state:
        st.session_state.validation_selected_items = set()

    # Batch action buttons at the top
    st.markdown("---")
    batch_col1, batch_col2, batch_col3, batch_col4 = st.columns([1, 2, 2, 4])

    with batch_col1:
        # Define callback to handle select all toggle
        def handle_select_all():
            # Use identifiers from session state (set before checkbox is rendered)
            page_ids = st.session_state.get('current_page_identifiers', set())

            # Debug: Track callback execution (admin only)
            effective_is_admin = st.session_state.get('effective_is_admin', False)
            if effective_is_admin:
                import datetime
                callback_log = st.session_state.get('_select_all_callback_log', [])
                callback_log.append({
                    'time': datetime.datetime.now().isoformat(),
                    'checked': st.session_state.select_all_validation_items,
                    'page_ids_count': len(page_ids)
                })
                st.session_state._select_all_callback_log = callback_log[-10:]  # Keep last 10

            if st.session_state.select_all_validation_items:
                # Add items from current page to selection
                st.session_state.validation_selected_items.update(page_ids)
                # Update individual checkbox widget states to sync visual appearance
                page_identifiers_list = st.session_state.get('current_page_identifiers_list', [])
                for idx, identifier in page_identifiers_list:
                    checkbox_key = f"checkbox_{identifier}_{idx}"
                    st.session_state[checkbox_key] = True
            else:
                # Deselect only items from current page
                st.session_state.validation_selected_items -= page_ids
                # Update individual checkbox widget states to sync visual appearance
                page_identifiers_list = st.session_state.get('current_page_identifiers_list', [])
                for idx, identifier in page_identifiers_list:
                    checkbox_key = f"checkbox_{identifier}_{idx}"
                    st.session_state[checkbox_key] = False

        # Select all checkbox with callback - executes BEFORE rerun
        select_all = st.checkbox(
            "Select All",
            key="select_all_validation_items",
            on_change=handle_select_all,
            help="Select/deselect all items on this page"
        )

    with batch_col2:
        selected_count = len(st.session_state.validation_selected_items)
        if selected_count > 0:
            # Calculate Impact Preview button - calculates proposed scores on-demand
            if st.button(f"📊 Preview Impact ({selected_count})", use_container_width=True, help="Calculate proposed scores for selected items"):
                st.session_state.show_impact_preview = True
                st.session_state.calculating_scores = True

    with batch_col3:
        if selected_count > 0:
            if st.button(f"✅ Approve ({selected_count})", type="primary", use_container_width=True):
                st.session_state.batch_action_mode = 'approve'
                st.session_state.show_batch_comment_form = True

    with batch_col4:
        if selected_count > 0:
            if st.button(f"❌ Reject ({selected_count})", type="secondary", use_container_width=True):
                st.session_state.batch_action_mode = 'reject'
                st.session_state.show_batch_comment_form = True

    # Show batch comment form if triggered
    if st.session_state.get('show_batch_comment_form', False):
        st.markdown("---")
        action_mode = st.session_state.get('batch_action_mode', 'approve')
        action_label = "Approval" if action_mode == 'approve' else "Rejection"

        with st.form(key="batch_validation_comment_form"):
            batch_comment = st.text_area(
                f"Batch {action_label} Comment (required)",
                placeholder=f"Enter your justification for this batch {action_label.lower()}...",
                help=f"This comment will be applied to all {selected_count} selected items"
            )

            col_submit, col_cancel = st.columns(2)
            with col_submit:
                submitted = st.form_submit_button(
                    f"Confirm {action_label}",
                    type="primary" if action_mode == 'approve' else "secondary",
                    use_container_width=True
                )
            with col_cancel:
                cancelled = st.form_submit_button("Cancel", use_container_width=True)

            if cancelled:
                st.session_state.show_batch_comment_form = False
                st.session_state.batch_action_mode = None
                st.rerun()

            if submitted:
                if not batch_comment or len(batch_comment.strip()) < 10:
                    st.error("Please provide a meaningful comment (at least 10 characters)")
                else:
                    # Process batch validation
                    with st.spinner(f"Processing {selected_count} items..."):
                        success_count = 0
                        failed_items = []

                        for identifier in st.session_state.validation_selected_items:
                            # Get item info
                            item_row = items_df[items_df['IDENTIFIER'] == identifier]
                            if item_row.empty:
                                continue

                            item_info = item_row.iloc[0]
                            hierarchy_model = item_info['HIERARCHY_MODEL']

                            # Get all pending changes for this item
                            changes_df = change_service.get_pending_changes_for_item(identifier, hierarchy_model)
                            if not changes_df.empty:
                                change_ids = changes_df['CHANGE_ID'].tolist()

                                # Validate changes
                                is_approved = (action_mode == 'approve')
                                if change_service.validate_changes(change_ids, is_approved, batch_comment):
                                    success_count += 1
                                else:
                                    failed_items.append(identifier)

                        # Show results
                        if success_count == selected_count:
                            st.success(f"✅ Successfully {action_label.lower()}ed {success_count} item(s)!")
                            st.info("💡 List is cached for 60 seconds. Click **'🔄 Refresh Data'** above to see updated list immediately.")
                            st.balloons()
                        elif success_count > 0:
                            st.warning(f"⚠️ {action_label}ed {success_count}/{selected_count} items. Failed: {', '.join(failed_items)}")
                            st.info("💡 Click **'🔄 Refresh Data'** to update the list.")
                        else:
                            st.error(f"❌ Failed to {action_label.lower()} any items")

                        # Clear selection and refresh
                        st.session_state.validation_selected_items = set()

                        # Delete Select All checkbox state (cannot modify after widget instantiated)
                        if 'select_all_validation_items' in st.session_state:
                            del st.session_state.select_all_validation_items

                        # Clear all individual checkbox states (checkbox_{identifier}_{idx})
                        checkbox_keys_to_clear = [k for k in st.session_state.keys() if k.startswith('checkbox_')]
                        for key in checkbox_keys_to_clear:
                            del st.session_state[key]

                        st.session_state.show_batch_comment_form = False
                        st.session_state.batch_action_mode = None

                        # Clear ONLY validation-related caches (faster than clearing ALL caches)
                        user_email = st.session_state.get('username', '')

                        # Clear scope cache
                        scope_cache_key = f"validation_scope_{user_email}"
                        if scope_cache_key in st.session_state:
                            del st.session_state[scope_cache_key]

                        # Clear ALL item cache keys (for all division/limit combinations)
                        keys_to_clear = [k for k in st.session_state.keys() if k.startswith('validation_items_')]
                        for key in keys_to_clear:
                            del st.session_state[key]

                        # Mark items as needing reload
                        st.session_state.validation_items_loaded = False

                        # Rerun to show updated list (cache cleared, will reload fresh data)
                        st.rerun()

    # Show Impact Preview if requested
    if st.session_state.get('show_impact_preview', False) and st.session_state.get('calculating_scores', False):
        st.markdown("---")
        st.markdown("### 📊 Impact Preview for Selected Items")

        with st.spinner("⚡ Calculating proposed scores for selected items..."):
            # Get selected items
            selected_items = items_df[items_df['IDENTIFIER'].isin(st.session_state.validation_selected_items)]

            if not selected_items.empty:
                # Calculate proposed scores for ONLY selected items
                identifiers = selected_items['IDENTIFIER'].tolist()
                hierarchy_models = selected_items['HIERARCHY_MODEL'].tolist()

                proposed_scores_df = change_service.calculate_proposed_scores(identifiers, hierarchy_models)

                # Merge with selected items
                preview_df = selected_items.merge(
                    proposed_scores_df,
                    on=['IDENTIFIER', 'HIERARCHY_MODEL'],
                    how='left'
                )

                # Calculate change
                preview_df['SCORE_CHANGE'] = preview_df['PROPOSED_SCORE'] - preview_df['CURRENT_SCORE']

                # Display preview table
                st.markdown("**Before → After Comparison:**")

                for _, row in preview_df.iterrows():
                    col1, col2, col3, col4, col5 = st.columns([2, 1, 1, 1, 1])

                    with col1:
                        st.write(f"**{row['IDENTIFIER']}** ({row['DIVISION']})")
                    with col2:
                        st.metric("Current", f"{row['CURRENT_SCORE']:.1f}%", label_visibility="collapsed")
                    with col3:
                        st.write("→")
                    with col4:
                        proposed = row.get('PROPOSED_SCORE', row['CURRENT_SCORE'])
                        st.metric("Proposed", f"{proposed:.1f}%", label_visibility="collapsed")
                    with col5:
                        change = row.get('SCORE_CHANGE', 0)
                        if change > 0:
                            st.success(f"+{change:.1f}% ⬆")
                        elif change < 0:
                            st.error(f"{change:.1f}% ⬇")
                        else:
                            st.info("No change")

                st.markdown("---")

                # Close button (Approve/Reject buttons are at the top of the page)
                if st.button("Close Preview", use_container_width=True):
                    st.session_state.show_impact_preview = False
                    st.session_state.calculating_scores = False
                    st.rerun()

        st.session_state.calculating_scores = False  # Mark calculation as complete

    # Create clickable buttons for each item instead of dataframe selection
    st.markdown("---")
    st.markdown("**Select items to validate individually or use checkboxes for batch validation:**")

    # Add header row with checkbox and Source/File columns
    col0, col1, col2, col3, col4, col5, col6, col7, col8, col9, col10 = st.columns([0.4, 2.2, 0.8, 1.8, 1, 1, 1, 1.2, 1.2, 1.4, 0.8])
    with col0:
        st.markdown("**☑️**")
    with col1:
        st.markdown("**Identifier**")
    with col2:
        st.markdown("**Source**")
    with col3:
        st.markdown("**File**")
    with col4:
        st.markdown("**Division**")
    with col5:
        st.markdown("**Changes**")
    with col6:
        st.markdown("**Current Score**")
    with col7:
        st.markdown("**Proposed Score**")
    with col8:
        st.markdown("**Level**")
    with col9:
        st.markdown("**Submitted By**")
    with col10:
        st.markdown("**Date**")

    st.markdown("---")

    # Track item rendering time (for performance debugging)
    items_render_start = get_time()

    for idx, row in items_df_page.iterrows():
        col0, col1, col2, col3, col4, col5, col6, col7, col8, col9, col10 = st.columns([0.4, 2.2, 0.8, 1.8, 1, 1, 1, 1.2, 1.2, 1.4, 0.8])

        # Check if this item is part of a batch
        is_batch_item = False
        batch_file = None
        if 'FILE_PATH' in row and pd.notna(row['FILE_PATH']):
            batch_file = row['FILE_PATH']
            if batch_file in batch_groups:
                is_batch_item = True

        # Determine icon and source type based on ASSESSMENT_TYPE (not FILE_PATH)
        # Priority: Batch (2+ Excel items) > Excel Upload > Manual Entry
        # 📁 = True batch (2+ items from same Excel file)
        # 📄 = Single Excel upload
        # ✏️ = Manual entry
        assessment_type = row.get('ASSESSMENT_TYPE', '')

        if is_batch_item:
            icon = "📁"
            source_label = "Batch"
            help_text = f"Part of batch upload: {batch_file}"
        elif assessment_type == "Excel Upload":
            icon = "📄"
            source_label = "Excel"
            help_text = f"Excel upload: {row.get('FILE_PATH', 'unknown')}"
        else:
            # Manual Entry or any other type
            icon = "✏️"
            source_label = "Manual"
            help_text = "Manual entry"

        # Add checkbox for batch selection
        with col0:
            identifier = row['IDENTIFIER']
            checkbox_key = f"checkbox_{identifier}_{idx}"

            # Initialize checkbox state if not exists (sync with selection set)
            if checkbox_key not in st.session_state:
                st.session_state[checkbox_key] = identifier in st.session_state.validation_selected_items

            # Define callback for this checkbox
            # NOTE: item_idx must be passed as parameter to avoid closure capturing
            # the loop variable idx, which would cause all callbacks to use last idx value
            def make_checkbox_callback(item_id, item_idx):
                def callback():
                    checkbox_key = f"checkbox_{item_id}_{item_idx}"
                    if st.session_state.get(checkbox_key, False):
                        st.session_state.validation_selected_items.add(item_id)
                    else:
                        st.session_state.validation_selected_items.discard(item_id)
                return callback

            # Checkbox controlled purely by session state (no value= parameter)
            checkbox_value = st.checkbox(
                "",
                key=checkbox_key,
                on_change=make_checkbox_callback(identifier, idx),
                label_visibility="collapsed"
            )

        with col1:
            button_label = f"{row['IDENTIFIER']}"
            if st.button(
                button_label,
                key=f"select_{row['IDENTIFIER']}_{idx}",
                use_container_width=True,
                type="secondary" if st.session_state.validation_selected_identifier != row['IDENTIFIER'] else "primary",
                help=help_text
            ):
                # Store selection in session state and rerun to show details
                st.session_state.validation_selected_identifier = row['IDENTIFIER']
                st.session_state.validation_selected_hierarchy = row['HIERARCHY_MODEL']
                st.session_state.validation_selected_item_info = row.to_dict()

                # Debug: Show Division value from row
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** 🔍 Division Debug - Item Selected")
                    st.write(f"  - Identifier: {row['IDENTIFIER']}")
                    st.write(f"  - Division from row: {row.get('DIVISION', 'NOT FOUND')}")
                    st.write(f"  - Division type: {type(row.get('DIVISION', None))}")
                    st.write(f"  - All row keys: {list(row.keys())}")

                st.rerun()

        with col2:
            # Source column with icon and label
            st.write(f"{icon} {source_label}")

        with col3:
            # File column - show filename for Excel uploads, empty for manual
            file_path = row.get('FILE_PATH', '')
            if file_path and pd.notna(file_path):
                # Extract just the filename from path
                filename = file_path.split('/')[-1] if '/' in file_path else file_path
                # Truncate long filenames
                if len(filename) > 25:
                    st.write(f"{filename[:22]}...")
                else:
                    st.write(filename)
            else:
                st.write("—")

        with col4:
            st.write(f"{row['DIVISION']}")
        with col5:
            st.write(f"📝 {row['PENDING_CHANGES']}")
        with col6:
            # Show CURRENT_SCORE (from fast query)
            if pd.notna(row.get('CURRENT_SCORE')) and row.get('CURRENT_SCORE') is not None:
                score = row['CURRENT_SCORE']
                # Color code the score
                if score >= 62.5:
                    st.success(f"⭐ {score:.1f}%")
                elif score >= 50:
                    st.warning(f"⭐ {score:.1f}%")
                elif score > 0:
                    st.error(f"⭐ {score:.1f}%")
                else:
                    st.write("⚪ 0.0%")
            else:
                st.write("➖ N/A")
        with col7:
            # Show PROPOSED_SCORE (calculated automatically)
            if pd.notna(row.get('PROPOSED_SCORE')) and row.get('PROPOSED_SCORE') is not None:
                proposed = row['PROPOSED_SCORE']
                current = row.get('CURRENT_SCORE', 0)
                # Show with arrow if different from current
                if proposed > current:
                    st.success(f"↗️ {proposed:.1f}%")
                elif proposed < current:
                    st.error(f"↘️ {proposed:.1f}%")
                else:
                    st.write(f"→ {proposed:.1f}%")
            else:
                st.write("➖ N/A")
        with col8:
            # Display hierarchy level
            st.write(f"{row['HIERARCHY_LEVEL']}")
        with col9:
            # Display submitted by
            submitted_by = row.get('SUBMITTED_BY', 'Unknown')
            # Truncate if too long
            if len(submitted_by) > 20:
                st.write(f"{submitted_by[:17]}...")
            else:
                st.write(f"{submitted_by}")
        with col10:
            # Display submission date
            if pd.notna(row.get('LATEST_CHANGE')):
                submission_date = pd.to_datetime(row['LATEST_CHANGE'])
                # Remove timezone info to allow comparison with timezone-naive now()
                if hasattr(submission_date, 'tz') and submission_date.tz is not None:
                    submission_date = submission_date.replace(tzinfo=None)
                # Show relative time if recent, otherwise show date
                try:
                    time_diff = pd.Timestamp.now() - submission_date
                    if time_diff.days == 0:
                        st.write("Today")
                    elif time_diff.days == 1:
                        st.write("1d ago")
                    elif time_diff.days < 7:
                        st.write(f"{time_diff.days}d")
                    else:
                        st.write(f"{submission_date.strftime('%d/%m')}")
                except TypeError:
                    # Fallback if timezone handling fails
                    st.write(f"{submission_date.strftime('%d/%m')}")
            else:
                st.write("N/A")

    # Track rendering completion time (for performance debugging)
    items_render_elapsed = get_time() - items_render_start
    page_render_elapsed = get_time() - page_render_start

    # Calculate absolute total time from outer function start
    tab_render_absolute_start = st.session_state.get('tab_render_absolute_start', page_render_start)
    absolute_total_time = get_time() - tab_render_absolute_start

    # Show comprehensive timing breakdown for admins
    effective_is_admin = st.session_state.get('effective_is_admin', False)
    if effective_is_admin:
        # Always show total time for admin (even if items render is fast)
        if items_render_elapsed > 5:
            st.warning(f"⏱️ **SLOW RENDER DETECTED:** {len(items_df_page)} items rendered in {items_render_elapsed:.2f}s (avg {(items_render_elapsed/len(items_df_page)):.2f}s per item) | Page inner time: {page_render_elapsed:.2f}s | **Total tab time: {absolute_total_time:.2f}s**")
        else:
            # Show total time even if items render is fast
            st.info(f"⏱️ **Total Render Time:** Items: {items_render_elapsed:.2f}s | Page inner: {page_render_elapsed:.2f}s | **Total tab time: {absolute_total_time:.2f}s**")

        # Show Select All callback debug log
        callback_log = st.session_state.get('_select_all_callback_log', [])
        if callback_log:
            with st.expander("🔧 [DEBUG] Select All Callback Log", expanded=False):
                for entry in callback_log:
                    st.write(f"**{entry['time']}**: Checked={entry['checked']}, Page IDs={entry['page_ids_count']}")


def render_item_validation_details(change_service: ChangeLogService, identifier: str, hierarchy_model: str, item_info: pd.Series):
    """Render detailed validation interface for a specific item"""
    st.markdown("---")

    # Header with clear selection button
    col_header, col_button = st.columns([5, 1])
    with col_header:
        st.markdown(f"### 🔍 Validating: **{identifier}**")
    with col_button:
        if st.button("❌ Clear", help="Clear selection and return to item list"):
            st.session_state.validation_selected_identifier = None
            st.rerun()

    # Item summary
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Division", item_info['DIVISION'])
    with col2:
        st.metric("Hierarchy", item_info['HIERARCHY_MODEL'])
    with col3:
        st.metric("Level", item_info['HIERARCHY_LEVEL'])
    with col4:
        st.metric("Changes", item_info['PENDING_CHANGES'])

    # Get detailed changes for this item with progress indicator
    with st.spinner("📥 Loading pending changes from database..."):
        changes_df = change_service.get_pending_changes_for_item(identifier, hierarchy_model)

    if changes_df.empty:
        st.error("❌ No pending changes found for this item")
        return

    # Show KPI-focused validation interface with progress indicator
    with st.spinner("🔍 Analyzing current assessment and KPI status..."):
        kpi_changes, has_validator_edits = render_kpi_validation_interface(
            identifier, hierarchy_model, item_info['HIERARCHY_LEVEL'], changes_df, change_service
        )

    # Update changes_df if validator made edits
    if has_validator_edits:
        changes_df = change_service.get_pending_changes_for_item(identifier, hierarchy_model)

    # Auto-select all changes for this assessment (batch validation)
    all_change_ids = changes_df['CHANGE_ID'].tolist()

    # Check for potential child assessment conflicts
    potential_conflicts = check_for_child_assessments(
        st.session_state.data_service,
        identifier,
        hierarchy_model,
        item_info['HIERARCHY_LEVEL']
    )

    # Validation actions
    if all_change_ids:
        st.markdown("#### ✅ Validation Decision")
        st.info(f"📝 Validating all {len(all_change_ids)} change(s) for this assessment")

        # Show warning if there are child assessments
        if potential_conflicts:
            st.warning("⚠️ **Inheritance Warning**")

            # Build detailed message based on assessment types
            directly_assessed_count = potential_conflicts.get('directly_assessed_count', 0)
            inherited_count = potential_conflicts.get('inherited_count', 0)

            warning_parts = [
                f"**This {item_info['HIERARCHY_LEVEL']} has {potential_conflicts['count']} child item(s) at lower levels:**\n"
            ]

            if directly_assessed_count > 0:
                warning_parts.append(f"- ⚠️ **{directly_assessed_count} directly assessed** (will be overridden)")
                directly_assessed_items = potential_conflicts.get('directly_assessed_items', [])
                if directly_assessed_items:
                    sample = directly_assessed_items[:3]
                    warning_parts.append(f"  - Examples: {', '.join(map(str, sample))}{' and more...' if len(directly_assessed_items) > 3 else ''}")

            if inherited_count > 0:
                warning_parts.append(f"- ℹ️ **{inherited_count} with inherited data only** (normal update)")

            warning_parts.append(f"\n**Affected levels:** {potential_conflicts['levels']}")

            if directly_assessed_count > 0:
                warning_parts.append("\n⚠️ **Warning:** Directly assessed child items will lose their specific assessments!")
                warning_parts.append("**Recommendation:** Review child assessments before approving to avoid unintended overwrites.")
            else:
                warning_parts.append("\nℹ️ **Note:** All child items only have inherited data, so this is a normal inheritance update.")

            st.error('\n'.join(warning_parts))

            # Add checkbox to confirm override (only if there are directly assessed children)
            if directly_assessed_count > 0:
                confirm_override = st.checkbox(
                    f"⚠️ I understand this will override {directly_assessed_count} directly assessed child item(s) and wish to proceed",
                    key=f"confirm_override_{identifier}"
                )
            else:
                # No directly assessed children, just show info checkbox
                confirm_override = st.checkbox(
                    f"✓ I acknowledge this will update {inherited_count} child item(s) with inherited data",
                    value=False,
                    key=f"confirm_override_{identifier}"
                )
                if not confirm_override:
                    st.info("💡 This is a normal inheritance update - no directly assessed items will be affected.")
        else:
            confirm_override = True  # No conflicts, proceed normally

        # Validation comment
        validation_comment = st.text_area(
            "Validation Comment (optional)",
            placeholder="Enter your validation decision rationale...",
            help="Provide context for your validation decision"
        )

        # Action buttons (simplified - all changes are validated together)
        col1, col2 = st.columns(2)

        with col1:
            if st.button("✅ Approve Assessment", type="primary", use_container_width=True, disabled=not confirm_override):
                if not confirm_override:
                    st.error("⚠️ Please confirm you understand the override implications before approving")
                else:
                    with st.spinner(f"✅ Approving {len(all_change_ids)} change(s) and applying to database..."):
                        if change_service.validate_changes(all_change_ids, True, validation_comment):
                            st.success(f"✅ Approved assessment for {identifier}")
                            st.balloons()

                            # Clear selection state
                            if f"changes_for_{identifier}" in st.session_state:
                                del st.session_state[f"changes_for_{identifier}"]

                            # Clear item selection to return to list view
                            st.session_state.validation_selected_identifier = None

                            # Clear ONLY validation-related caches (faster than clearing ALL caches)
                            user_email = st.session_state.get('username', '')

                            # Clear scope cache to refresh division list
                            scope_cache_key = f"validation_scope_{user_email}"
                            if scope_cache_key in st.session_state:
                                del st.session_state[scope_cache_key]

                            # Clear validation items cache to refresh the list
                            keys_to_clear = [k for k in st.session_state.keys() if k.startswith('validation_items_')]
                            for key in keys_to_clear:
                                del st.session_state[key]

                            # Mark items as needing reload
                            st.session_state.validation_items_loaded = False

                            # Rerun to show updated list (cache cleared, will reload fresh data)
                            st.rerun()
                        else:
                            st.error("❌ Failed to approve assessment")

        with col2:
            if st.button("❌ Reject Assessment", type="secondary", use_container_width=True):
                with st.spinner(f"❌ Rejecting {len(all_change_ids)} change(s)..."):
                    if change_service.validate_changes(all_change_ids, False, validation_comment):
                        st.warning(f"❌ Rejected assessment for {identifier}")

                        # Clear selection state
                        if f"changes_for_{identifier}" in st.session_state:
                            del st.session_state[f"changes_for_{identifier}"]

                        # Clear item selection to return to list view
                        st.session_state.validation_selected_identifier = None

                        # Clear ONLY validation-related caches (faster than clearing ALL caches)
                        user_email = st.session_state.get('username', '')

                        # Clear scope cache to refresh division list
                        scope_cache_key = f"validation_scope_{user_email}"
                        if scope_cache_key in st.session_state:
                            del st.session_state[scope_cache_key]

                        # Clear validation items cache to refresh the list
                        keys_to_clear = [k for k in st.session_state.keys() if k.startswith('validation_items_')]
                        for key in keys_to_clear:
                            del st.session_state[key]

                        # Mark items as needing reload
                        st.session_state.validation_items_loaded = False

                        # Rerun to show updated list (cache cleared, will reload fresh data)
                        st.rerun()
                    else:
                        st.error("❌ Failed to reject assessment")

    else:
        st.info("👆 Select one or more changes above to validate them")


def render_validated_excel_files_view(change_service: ChangeLogService):
    """Render validated Excel files view for audit purposes"""

    user_email = st.session_state.get('username', '')

    # Load filter options (cached)
    history_excel_cache_key = f"history_excel_filters_{user_email}"
    if history_excel_cache_key not in st.session_state:
        try:
            # Get distinct divisions and validators from validated Excel files
            filter_query = """
            SELECT
                SPLIT_PART(cl.DIVISION, ' ', 1) AS DIVISION,
                cl.VALIDATION_USER_EMAIL AS VALIDATOR
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            WHERE cl.FILE_PATH IS NOT NULL
              AND cl.FILE_PATH != ''
              AND cl.ASSESSMENT_TYPE = 'Excel Upload'
              AND cl.IS_VALIDATED IS NOT NULL
              AND cl.DIVISION IS NOT NULL
            """
            filter_df = change_service.session.sql(filter_query).to_pandas()
            divisions = sorted([d for d in filter_df['DIVISION'].dropna().unique() if d and d != 'Unknown'])
            validators = sorted([v for v in filter_df['VALIDATOR'].dropna().unique() if v])
            st.session_state[history_excel_cache_key] = {
                'divisions': divisions,
                'validators': validators
            }
        except Exception:
            st.session_state[history_excel_cache_key] = {'divisions': [], 'validators': []}

    filter_options = st.session_state.get(history_excel_cache_key, {'divisions': [], 'validators': []})

    # Filters - Row 1
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        status_filter = st.selectbox(
            "Status",
            options=["All", "Approved", "Rejected"],
            index=0,
            key="validated_files_status"
        )
    with col2:
        days_back = st.selectbox(
            "Time Period",
            options=[7, 14, 30, 90, 180, 365],
            index=2,
            format_func=lambda x: f"Last {x} days",
            key="validated_files_days"
        )
    with col3:
        division_options = ["All"] + filter_options['divisions']
        division_filter = st.selectbox(
            "Division",
            options=division_options,
            index=0,
            key="validated_files_division"
        )
    with col4:
        validator_options = ["All"] + filter_options['validators']
        validator_filter = st.selectbox(
            "Validated By",
            options=validator_options,
            index=0,
            key="validated_files_validator",
            format_func=lambda x: x.split('@')[0] if '@' in str(x) else x
        )

    # Filters - Row 2 (file name search)
    col1, col2 = st.columns([3, 1])
    with col1:
        file_search = st.text_input(
            "Search File Name",
            placeholder="Enter file name to search...",
            key="validated_files_search"
        )
    with col2:
        st.write("")  # Spacer for alignment
        if st.button("Clear Filters", key="validated_files_clear"):
            # Clear filter cache to refresh
            if history_excel_cache_key in st.session_state:
                del st.session_state[history_excel_cache_key]
            st.rerun()

    # Initialize session state for expanded file
    if 'validated_file_expanded' not in st.session_state:
        st.session_state.validated_file_expanded = None

    # Get validated Excel files with filters
    status_map = {"All": "all", "Approved": "approved", "Rejected": "rejected"}
    with st.spinner("Loading validated Excel files..."):
        files_df = change_service.get_validated_excel_files(
            status_filter=status_map[status_filter],
            days_back=days_back,
            division=division_filter if division_filter != "All" else None,
            validator=validator_filter if validator_filter != "All" else None,
            file_name_search=file_search if file_search else None
        )

    if files_df.empty:
        st.info(f"No validated Excel files in the last {days_back} days.")
        return

    # Show file count
    st.markdown(f"**{len(files_df)} Excel file(s)** validated in the last {days_back} days")

    # Metrics
    col1, col2, col3 = st.columns(3)
    with col1:
        approved_count = len(files_df[files_df['STATUS'] == 'Approved'])
        st.metric("Approved Files", approved_count)
    with col2:
        rejected_count = len(files_df[files_df['STATUS'] == 'Rejected'])
        st.metric("Rejected Files", rejected_count)
    with col3:
        total_items = files_df['ITEM_COUNT'].sum()
        st.metric("Total Items", int(total_items))

    st.markdown("---")

    # Table header
    col0, col1, col2, col3, col4, col5, col6, col7 = st.columns([2.5, 0.6, 0.8, 1.2, 1, 1.5, 1.2, 0.8])
    with col0:
        st.markdown("**File Name**")
    with col1:
        st.markdown("**Items**")
    with col2:
        st.markdown("**Avg Score**")
    with col3:
        st.markdown("**Division(s)**")
    with col4:
        st.markdown("**Status**")
    with col5:
        st.markdown("**Validated By**")
    with col6:
        st.markdown("**Level(s)**")
    with col7:
        st.markdown("**Date**")

    st.markdown("---")

    # Render each file row
    for idx, row in files_df.iterrows():
        file_path = row['FILE_PATH']
        filename = file_path.split('/')[-1] if '/' in file_path else file_path

        col0, col1, col2, col3, col4, col5, col6, col7 = st.columns([2.5, 0.6, 0.8, 1.2, 1, 1.5, 1.2, 0.8])

        # File name with expand button
        with col0:
            display_name = filename if len(filename) <= 35 else filename[:32] + "..."
            is_expanded = st.session_state.validated_file_expanded == file_path
            expand_icon = "▼" if is_expanded else "▶"

            if st.button(
                f"{expand_icon} {display_name}",
                key=f"validated_file_expand_{idx}",
                use_container_width=True,
                help=filename if len(filename) > 35 else None
            ):
                if is_expanded:
                    st.session_state.validated_file_expanded = None
                else:
                    st.session_state.validated_file_expanded = file_path
                st.rerun()

        # Item count
        with col1:
            st.write(f"📝 {row['ITEM_COUNT']}")

        # Avg Score
        with col2:
            avg_score = row.get('AVG_SCORE')
            if pd.notna(avg_score) and avg_score is not None:
                score_val = float(avg_score)
                if score_val >= 50:
                    st.markdown(f"<div style='background-color: #d4edda; padding: 4px 8px; border-radius: 4px; text-align: center;'>📊 {score_val:.1f}%</div>", unsafe_allow_html=True)
                elif score_val >= 25:
                    st.markdown(f"<div style='background-color: #fff3cd; padding: 4px 8px; border-radius: 4px; text-align: center;'>📊 {score_val:.1f}%</div>", unsafe_allow_html=True)
                else:
                    st.markdown(f"<div style='background-color: #f8d7da; padding: 4px 8px; border-radius: 4px; text-align: center;'>📊 {score_val:.1f}%</div>", unsafe_allow_html=True)
            else:
                st.write("—")

        # Divisions
        with col3:
            divisions = row.get('DIVISIONS', 'Unknown')
            if len(divisions) > 15:
                st.write(f"{divisions[:12]}...")
            else:
                st.write(divisions)

        # Status with color
        with col4:
            status = row.get('STATUS', 'Unknown')
            if status == 'Approved':
                st.success("Approved")
            elif status == 'Rejected':
                st.error("Rejected")
            else:
                st.warning("Mixed")

        # Validated by
        with col5:
            validated_by = row.get('VALIDATED_BY', 'Unknown')
            if len(validated_by) > 18:
                st.write(f"{validated_by[:15]}...")
            else:
                st.write(validated_by)

        # Hierarchy levels
        with col6:
            levels = row.get('HIERARCHY_LEVELS', '')
            if 'CID Level' in levels:
                import re
                level_nums = re.findall(r'CID Level (\d+)', levels)
                if level_nums:
                    st.write(f"CID L{','.join(level_nums)}")
                else:
                    st.write(levels[:15] + "..." if len(levels) > 15 else levels)
            else:
                st.write(levels[:15] + "..." if len(levels) > 15 else levels)

        # Date
        with col7:
            if pd.notna(row.get('VALIDATION_DATE')):
                validation_date = pd.to_datetime(row['VALIDATION_DATE'])
                if hasattr(validation_date, 'tz') and validation_date.tz is not None:
                    validation_date = validation_date.replace(tzinfo=None)
                try:
                    time_diff = pd.Timestamp.now() - validation_date
                    if time_diff.days == 0:
                        st.write("Today")
                    elif time_diff.days == 1:
                        st.write("1d ago")
                    elif time_diff.days < 7:
                        st.write(f"{time_diff.days}d")
                    else:
                        st.write(f"{validation_date.strftime('%d/%m')}")
                except TypeError:
                    st.write(f"{validation_date.strftime('%d/%m')}")
            else:
                st.write("N/A")

        # Expanded details - show items in this file
        if st.session_state.validated_file_expanded == file_path:
            with st.container():
                st.markdown(f"**Items in {filename}:**")

                # Show rejection reason if rejected
                if row.get('STATUS') == 'Rejected' and pd.notna(row.get('REJECTION_REASON')):
                    st.error(f"**Rejection Reason:** {row['REJECTION_REASON']}")

                # Get validated items for this file
                items_df = change_service.get_validated_items_for_file(file_path)

                if not items_df.empty:
                    # Add status column
                    items_df['Status'] = items_df['IS_VALIDATED'].apply(
                        lambda x: '✅ Approved' if x else '❌ Rejected'
                    )

                    # Display as a compact table
                    display_df = items_df[['IDENTIFIER', 'DIVISION', 'HIERARCHY_LEVEL', 'Status', 'CURRENT_SCORE']].copy()
                    display_df.columns = ['Identifier', 'Division', 'Level', 'Status', 'Score']
                    display_df['Score'] = display_df['Score'].apply(lambda x: f"{x:.1f}%" if pd.notna(x) else "N/A")

                    st.dataframe(
                        display_df,
                        use_container_width=True,
                        hide_index=True,
                        height=min(len(display_df) * 35 + 38, 300)
                    )
                else:
                    st.info("No items found for this file.")

                st.markdown("---")


def render_validation_history(change_service: ChangeLogService):
    """Render validation history with two-level view: assessments and field details

    Pattern: Matches 'Validate Items' tab behavior:
    - Preloads divisions on initial render
    - User selects filters, then clicks 'Load Items'
    - No pagination - loads the number of items user selects
    - Sort order is respected in database query before LIMIT
    """
    st.subheader("📜 Validation History")

    # View mode selector
    history_view_options = ["📋 By Assessment", "📁 By Excel File"]
    history_view = st.pills(
        "View Mode",
        history_view_options,
        selection_mode="single",
        default="📋 By Assessment",
        key="history_view_selector"
    )

    if history_view == "📁 By Excel File":
        render_validated_excel_files_view(change_service)
        return

    # Info message before loading
    st.info("👆 Select your filters below, then click **'📥 Load Items'** to see validation history.")

    # Filter options - similar to Validate Items tab
    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        show_approved = st.checkbox("✅ Show Approved", value=True)
    with col2:
        show_rejected = st.checkbox("❌ Show Rejected", value=True)
    with col3:
        # Division filter - preload on initial render (same as Validate Items)
        user_email = st.session_state.get('username', '')
        history_divisions_cache_key = f"validation_history_divisions_{user_email}"

        # Simple query - just get divisions user has RLS access to (FAST)
        # The actual filtering by validated entries happens when loading data
        if history_divisions_cache_key not in st.session_state:
            with st.spinner("Loading divisions..."):
                division_query = """
                SELECT DISTINCT LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) as DIVISION
                FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
                WHERE COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
                  AND TRIM(COALESCE(TEMP_DIVISION, "Division")) != ''
                ORDER BY DIVISION
                """
                try:
                    divisions_df = change_service.session.sql(division_query).to_pandas()
                    st.session_state[history_divisions_cache_key] = divisions_df['DIVISION'].tolist()
                except Exception:
                    st.session_state[history_divisions_cache_key] = []

        divisions_list = st.session_state.get(history_divisions_cache_key, [])
        division_options = ["All Divisions"] + divisions_list

        filter_division = st.selectbox(
            "🏢 Division",
            options=division_options,
            help="Filter history by division"
        )
    with col4:
        days_back = st.selectbox("📅 Time Period",
                                options=[7, 14, 30, 90],
                                index=3,  # Default to 90 days
                                format_func=lambda x: f"Last {x} days")
    with col5:
        # Item limit instead of pagination (like Validate Items)
        item_limit = st.selectbox("📊 Items to Load",
                                  options=[10, 20, 50, 100, 200],
                                  index=0,
                                  help="Number of items to load from database")

    # Sort order filter (like Validate Items)
    col1, col2 = st.columns([1, 4])
    with col1:
        sort_order = st.selectbox(
            "📅 Sort by Date",
            options=["Newest First", "Oldest First"],
            index=0,
            help="Sort items by validation date"
        )

    # Load and Refresh buttons (like Validate Items)
    col1, col2, col3 = st.columns([1, 1, 3])
    with col1:
        load_button = st.button(
            "📥 Load Items",
            type="primary",
            use_container_width=True,
            help="Load validation history from database"
        )
    with col2:
        refresh_button = st.button(
            "🔄 Refresh",
            use_container_width=True,
            help="Clear cache and reload"
        )

    # Initialize items_loaded flag
    if 'validation_history_loaded' not in st.session_state:
        st.session_state.validation_history_loaded = False

    # Cache key based on filters
    sort_oldest_first = (sort_order == "Oldest First")
    items_cache_key = f"validation_history_items_{user_email}_{filter_division}_{days_back}_{item_limit}_{sort_order}_{show_approved}_{show_rejected}"

    # Clear cache on refresh
    if refresh_button:
        keys_to_clear = [k for k in st.session_state.keys() if k.startswith('validation_history_')]
        for key in keys_to_clear:
            del st.session_state[key]
        st.session_state.validation_history_loaded = False
        st.success("Cache cleared!")
        st.rerun()

    # Only load when button is clicked or already loaded
    if not (load_button or st.session_state.validation_history_loaded):
        return

    st.session_state.validation_history_loaded = True

    # Check cache
    import time
    cache_timestamp_key = f"{items_cache_key}_timestamp"
    current_time = time.time()

    if (items_cache_key in st.session_state and
        cache_timestamp_key in st.session_state and
        (current_time - st.session_state[cache_timestamp_key]) < 300):  # 5 minute cache
        summary_df = st.session_state[items_cache_key]
        total_count = len(summary_df)
    else:
        # Load from database
        with st.spinner(f"Loading up to {item_limit} validated assessments..."):
            summary_df, total_count = change_service.get_validated_assessments_summary(
                show_approved=show_approved,
                show_rejected=show_rejected,
                days_back=days_back,
                user_email=user_email,
                filter_division=filter_division if filter_division != "All Divisions" else None,
                limit=item_limit,
                offset=0,
                sort_oldest_first=sort_oldest_first
            )
            # Cache results
            st.session_state[items_cache_key] = summary_df
            st.session_state[cache_timestamp_key] = current_time

    st.caption("📊 Data Source: T_CIRCULARITY_CHANGE_LOG (validated records)")

    if summary_df.empty:
        st.info(f"📭 No validation history in the last {days_back} days")
        return

    # Show count info (no pagination)
    st.markdown(f"*Showing {len(summary_df)} of {total_count} assessment(s)*")

    # Display metrics based on summary
    col1, col2, col3 = st.columns(3)
    with col1:
        approved_assessments = len(summary_df[summary_df['OVERALL_STATUS'] == '✅ All Approved'])
        st.metric("✅ Approved", approved_assessments)
    with col2:
        rejected_assessments = len(summary_df[summary_df['OVERALL_STATUS'] == '❌ All Rejected'])
        st.metric("❌ Rejected", rejected_assessments)
    with col3:
        total_changes = summary_df['TOTAL_CHANGES'].sum()
        st.metric("📝 Total Changes", int(total_changes))

    st.markdown("---")
    st.markdown("### 📋 Validated Assessments")
    st.markdown("*Click on an assessment to see detailed field changes*")

    # Display assessment summary with clickable rows
    for idx, row in summary_df.iterrows():
        # Create expander for each assessment
        status_icon = row['OVERALL_STATUS'].split()[0]  # Get emoji part
        header = f"{status_icon} **{row['IDENTIFIER']}** - {row['DIVISION']} ({row['TOTAL_CHANGES']} changes)"

        with st.expander(header, expanded=False):
            # Show summary info
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                st.metric("Level", row['HIERARCHY_LEVEL'])
            with col2:
                st.metric("✅ Approved", int(row['APPROVED_CHANGES']))
            with col3:
                st.metric("❌ Rejected", int(row['REJECTED_CHANGES']))
            with col4:
                validated_date = pd.to_datetime(row['LATEST_VALIDATION'])
                st.metric("Validated", validated_date.strftime('%Y-%m-%d'))

            # Show who was involved
            st.write(f"**Submitted by:** {row['SUBMITTED_BY']}")
            st.write(f"**Validated by:** {row['VALIDATED_BY']}")

            if pd.notna(row['FILE_PATH']):
                st.write(f"**Source:** 📄 {row['FILE_PATH']}")

            st.markdown("---")
            st.markdown("#### 📝 Field Changes")

            # Get detailed field changes for this assessment
            field_changes = change_service.get_validated_changes_for_assessment(
                row['IDENTIFIER'],
                row['HIERARCHY_MODEL']
            )

            if not field_changes.empty:
                # Configure columns for detailed view
                column_config = {
                    'FIELD_UPDATED': st.column_config.TextColumn('Field', width="medium"),
                    'OLD_VALUE': st.column_config.TextColumn('Old Value', width="medium"),
                    'NEW_VALUE': st.column_config.TextColumn('New Value', width="medium"),
                    'Status': st.column_config.TextColumn('Status', width="small"),
                    'CHANGE_VALIDATION_TIMESTAMP': st.column_config.DatetimeColumn('Validated', format="DD/MM/YYYY HH:mm"),
                    'VALIDATION_USER_EMAIL': st.column_config.TextColumn('Validated By'),
                    'VALIDATION_COMMENT': st.column_config.TextColumn('Comment')
                }

                # Display field changes
                st.dataframe(
                    field_changes[['FIELD_UPDATED', 'OLD_VALUE', 'NEW_VALUE', 'Status',
                                  'CHANGE_VALIDATION_TIMESTAMP', 'VALIDATION_USER_EMAIL', 'VALIDATION_COMMENT']],
                    column_config=column_config,
                    use_container_width=True,
                    hide_index=True
                )
            else:
                st.info("No field changes found for this assessment")


def render_validation_stats(change_service: ChangeLogService):
    """Render enhanced validation statistics"""
    st.subheader("📊 Validation Statistics")

    try:
        # Get enhanced statistics
        stats_query = """
        SELECT
            USER_EMAIL,
            COUNT(*) as total_changes,
            COUNT(CASE WHEN IS_VALIDATED IS NULL THEN 1 END) as pending,
            COUNT(CASE WHEN IS_VALIDATED = TRUE THEN 1 END) as approved,
            COUNT(CASE WHEN IS_VALIDATED = FALSE THEN 1 END) as rejected,
            ROUND(
                COUNT(CASE WHEN IS_VALIDATED = TRUE THEN 1 END) * 100.0 /
                NULLIF(COUNT(CASE WHEN IS_VALIDATED IS NOT NULL THEN 1 END), 0),
                1
            ) as approval_rate
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
        GROUP BY USER_EMAIL
        ORDER BY total_changes DESC
        """

        stats_df = change_service.session.sql(stats_query).to_pandas()

        if not stats_df.empty:
            # User statistics with enhanced metrics
            st.markdown("### 👥 Submission Statistics by User")

            enhanced_column_config = {
                'USER_EMAIL': st.column_config.TextColumn('User'),
                'TOTAL_CHANGES': st.column_config.NumberColumn('Total Submitted'),
                'PENDING': st.column_config.NumberColumn('Pending'),
                'APPROVED': st.column_config.NumberColumn('Approved'),
                'REJECTED': st.column_config.NumberColumn('Rejected'),
                'APPROVAL_RATE': st.column_config.NumberColumn('Approval Rate (%)', format="%.1f%%")
            }

            st.dataframe(
                stats_df,
                column_config=enhanced_column_config,
                use_container_width=True,
                hide_index=True
            )

        # Recent activity chart
        st.markdown("### 📈 Recent Validation Activity (Last 30 Days)")
        st.caption("📊 Data Source: T_CIRCULARITY_CHANGE_LOG")
        recent_query = """
        SELECT
            DATE_TRUNC('day', CHANGE_TIMESTAMP) as date,
            COUNT(*) as changes_submitted,
            COUNT(CASE WHEN IS_VALIDATED IS NOT NULL THEN 1 END) as changes_validated
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
        WHERE CHANGE_TIMESTAMP >= DATEADD(day, -30, CURRENT_DATE())
        GROUP BY DATE_TRUNC('day', CHANGE_TIMESTAMP)
        ORDER BY date DESC
        """

        recent_df = change_service.session.sql(recent_query).to_pandas()

        if not recent_df.empty:
            st.line_chart(
                recent_df.set_index('DATE')[['CHANGES_SUBMITTED', 'CHANGES_VALIDATED']],
                use_container_width=True
            )
        else:
            st.info("📊 No recent activity data available")

    except Exception as e:
        st.error(f"❌ Error loading statistics: {str(e)}")


def render_excel_files_validation_tab(change_service, scope, user_email, is_admin):
    """
    Excel Files validation mode - file-level view for fast bulk validation.
    Shows Excel files grouped by FILE_PATH with aggregated scores for quick approve/reject.
    """
    st.subheader("📁 Excel Files Validation")
    st.markdown("**Validate entire Excel files at once.** Each row represents one uploaded file with all its items.")

    # Check if user can validate
    if not scope.get('can_validate', False) and not is_admin:
        st.warning("You don't have validation permissions.")
        return

    # Initialize session state for file selection
    if 'excel_file_selected_items' not in st.session_state:
        st.session_state.excel_file_selected_items = set()
    if 'excel_file_expanded' not in st.session_state:
        st.session_state.excel_file_expanded = None
    if 'excel_files_loaded' not in st.session_state:
        st.session_state.excel_files_loaded = False

    # Load divisions from changelog (fast query - no RLS join)
    excel_divisions_cache_key = f"excel_files_divisions_{user_email}"
    if excel_divisions_cache_key not in st.session_state:
        try:
            # Fast query: get distinct divisions directly from changelog DIVISION column
            # Use SPLIT_PART to extract just the division code (e.g., "ELSB" from "ELSB Smart Buildings")
            division_query = """
            SELECT DISTINCT SPLIT_PART(cl.DIVISION, ' ', 1) AS DIVISION
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            WHERE cl.FILE_PATH IS NOT NULL
              AND cl.FILE_PATH != ''
              AND cl.ASSESSMENT_TYPE = 'Excel Upload'
              AND cl.IS_VALIDATED IS NULL
              AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
              AND cl.DIVISION IS NOT NULL
              AND cl.DIVISION != ''
            ORDER BY DIVISION
            """
            divisions_df = change_service.session.sql(division_query).to_pandas()
            st.session_state[excel_divisions_cache_key] = [d for d in divisions_df['DIVISION'].tolist() if d and d != 'Unknown']
        except Exception as e:
            st.session_state[excel_divisions_cache_key] = []

    divisions_list = st.session_state.get(excel_divisions_cache_key, [])

    # Filters - show before loading data
    col1, col2, col3, col4, col5 = st.columns([1.5, 1.5, 1, 1, 1])
    with col1:
        division_options = ["All"] + sorted(divisions_list) if divisions_list else ["All"]
        division_filter = st.selectbox(
            "Division",
            options=division_options,
            key="excel_files_division_filter"
        )
    with col2:
        sort_order = st.selectbox(
            "Sort by",
            options=["Newest First", "Oldest First"],
            key="excel_files_sort"
        )
    with col3:
        limit_options = [10, 20, 50, 100]
        limit_filter = st.selectbox(
            "Show",
            options=limit_options,
            index=1,  # Default to 20
            format_func=lambda x: f"{x} files",
            key="excel_files_limit"
        )
    with col4:
        load_button = st.button("Load Files", type="primary", use_container_width=True)
    with col5:
        refresh_button = st.button("Refresh", use_container_width=True, key="excel_files_refresh")

    # Handle refresh
    if refresh_button:
        # Clear caches
        if excel_divisions_cache_key in st.session_state:
            del st.session_state[excel_divisions_cache_key]
        st.session_state.excel_files_loaded = False
        st.session_state.excel_files_df = None  # Clear cached file data
        st.session_state.excel_file_selected_items = set()
        st.session_state.excel_file_expanded = None
        st.rerun()

    # Load data only when button clicked or already loaded
    files_df = pd.DataFrame()

    # Only load data when button is clicked (not on every rerun)
    # Cache the data in session state to avoid reloading on checkbox clicks
    if load_button:
        st.session_state.excel_files_loaded = True
        # Clear cached data to force reload
        st.session_state.excel_files_df = None

    if st.session_state.excel_files_loaded:
        # Use cached data if available, otherwise load
        if st.session_state.get('excel_files_df') is None:
            with st.spinner("Loading Excel files..."):
                files_df = change_service.get_excel_files_pending_validation(
                    division=division_filter if division_filter != "All" else None,
                    user_email=user_email,
                    limit=limit_filter
                )

                # Calculate scores for all files using sample identifiers
                # All items in same Excel have same score, so we use one sample identifier per file
                if not files_df.empty and 'SAMPLE_IDENTIFIER' in files_df.columns:
                    sample_identifiers = files_df['SAMPLE_IDENTIFIER'].tolist()
                    hierarchy_models = files_df['HIERARCHY_MODEL'].tolist()

                    scores_df = change_service.calculate_proposed_scores(sample_identifiers, hierarchy_models)

                    if not scores_df.empty:
                        # Merge scores back to files_df
                        scores_df = scores_df.rename(columns={'PROPOSED_SCORE': 'AVG_PROPOSED_SCORE'})
                        files_df = files_df.merge(
                            scores_df[['IDENTIFIER', 'AVG_PROPOSED_SCORE']],
                            left_on='SAMPLE_IDENTIFIER',
                            right_on='IDENTIFIER',
                            how='left'
                        )
                        # Drop the duplicate IDENTIFIER column from merge
                        if 'IDENTIFIER' in files_df.columns:
                            files_df = files_df.drop(columns=['IDENTIFIER'])
                    else:
                        files_df['AVG_PROPOSED_SCORE'] = None

                # Cache the loaded data
                st.session_state.excel_files_df = files_df
        else:
            files_df = st.session_state.excel_files_df

        # Apply sort
        if not files_df.empty and 'LATEST_CHANGE' in files_df.columns:
            ascending = (sort_order == "Oldest First")
            files_df = files_df.sort_values(by='LATEST_CHANGE', ascending=ascending)

    if not st.session_state.excel_files_loaded:
        st.info("Select filters and click **Load Files** to view pending Excel files.")
        return

    if files_df.empty:
        st.info("No Excel files pending validation matching your filters.")
        return

    # Show file count
    st.markdown(f"**{len(files_df)} Excel file(s)** pending validation")

    # Batch action buttons at top
    col_select, col_approve, col_reject = st.columns([2, 1, 1])

    with col_select:
        # Select all checkbox
        all_files = set(files_df['FILE_PATH'].tolist())
        all_selected = st.session_state.excel_file_selected_items == all_files and len(all_files) > 0

        if st.checkbox("Select All Files", value=all_selected, key="excel_files_select_all"):
            st.session_state.excel_file_selected_items = all_files
        else:
            if all_selected:
                st.session_state.excel_file_selected_items = set()

        selected_count = len(st.session_state.excel_file_selected_items)
        if selected_count > 0:
            st.caption(f"{selected_count} file(s) selected")

    with col_approve:
        approve_disabled = selected_count == 0
        if st.button("Approve Selected", type="primary", disabled=approve_disabled, key="excel_batch_approve"):
            # Get all identifiers from selected files
            selected_identifiers = []
            selected_hierarchy_models = []

            for file_path in st.session_state.excel_file_selected_items:
                file_row = files_df[files_df['FILE_PATH'] == file_path].iloc[0]
                identifiers = file_row['IDENTIFIERS'].split(',') if file_row['IDENTIFIERS'] else []
                hierarchy_model = file_row['HIERARCHY_MODEL']

                for ident in identifiers:
                    selected_identifiers.append(ident.strip())
                    selected_hierarchy_models.append(hierarchy_model)

            if selected_identifiers:
                with st.spinner(f"Approving {len(selected_identifiers)} items from {selected_count} file(s)..."):
                    # Query for change IDs using identifiers
                    placeholders = ', '.join(['?' for _ in selected_identifiers])
                    change_ids_query = f"""
                    SELECT CHANGE_ID, IDENTIFIER
                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
                    WHERE IDENTIFIER IN ({placeholders})
                    AND IS_VALIDATED IS NULL
                    AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
                    """
                    changes_df = change_service.session.sql(change_ids_query, selected_identifiers).to_pandas()

                    if len(changes_df) > 0:
                        all_change_ids = changes_df['CHANGE_ID'].tolist()
                        if change_service.validate_changes(all_change_ids, True, None):
                            success_count = len(selected_identifiers)
                            st.success(f"Approved {success_count} items from {selected_count} file(s)")
                        else:
                            st.error("Failed to approve items")
                    else:
                        st.warning("No pending changes found for selected items")

                    st.session_state.excel_file_selected_items = set()
                    st.rerun()

    with col_reject:
        reject_disabled = selected_count == 0
        if st.button("Reject Selected", type="secondary", disabled=reject_disabled, key="excel_batch_reject"):
            st.session_state.excel_files_show_reject_dialog = True

    # Rejection dialog
    if st.session_state.get('excel_files_show_reject_dialog', False):
        with st.form("excel_files_reject_form"):
            st.markdown("**Rejection Reason (required)**")
            rejection_reason = st.text_area("Provide a reason for rejection:", key="excel_reject_reason")

            col1, col2 = st.columns(2)
            with col1:
                if st.form_submit_button("Confirm Rejection", type="primary"):
                    if not rejection_reason.strip():
                        st.error("Please provide a rejection reason.")
                    else:
                        # Get all identifiers from selected files
                        selected_identifiers = []
                        selected_hierarchy_models = []

                        for file_path in st.session_state.excel_file_selected_items:
                            file_row = files_df[files_df['FILE_PATH'] == file_path].iloc[0]
                            identifiers = file_row['IDENTIFIERS'].split(',') if file_row['IDENTIFIERS'] else []
                            hierarchy_model = file_row['HIERARCHY_MODEL']

                            for ident in identifiers:
                                selected_identifiers.append(ident.strip())
                                selected_hierarchy_models.append(hierarchy_model)

                        if selected_identifiers:
                            with st.spinner(f"Rejecting {len(selected_identifiers)} items..."):
                                # Query for change IDs using identifiers
                                placeholders = ', '.join(['?' for _ in selected_identifiers])
                                change_ids_query = f"""
                                SELECT CHANGE_ID, IDENTIFIER
                                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
                                WHERE IDENTIFIER IN ({placeholders})
                                AND IS_VALIDATED IS NULL
                                AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
                                """
                                changes_df = change_service.session.sql(change_ids_query, selected_identifiers).to_pandas()

                                if len(changes_df) > 0:
                                    all_change_ids = changes_df['CHANGE_ID'].tolist()
                                    if change_service.validate_changes(all_change_ids, False, rejection_reason.strip()):
                                        success_count = len(selected_identifiers)
                                        st.success(f"Rejected {success_count} items")
                                    else:
                                        st.error("Failed to reject items")
                                else:
                                    st.warning("No pending changes found for selected items")

                                st.session_state.excel_file_selected_items = set()
                                st.session_state.excel_files_show_reject_dialog = False
                                st.rerun()
            with col2:
                if st.form_submit_button("Cancel"):
                    st.session_state.excel_files_show_reject_dialog = False
                    st.rerun()

    st.markdown("---")

    # Table header
    col0, col1, col2, col3, col4, col5, col6, col7 = st.columns([0.4, 2.2, 0.6, 1, 1, 1.8, 0.8, 0.8])
    with col0:
        st.markdown("**☑️**")
    with col1:
        st.markdown("**File Name**")
    with col2:
        st.markdown("**Items**")
    with col3:
        st.markdown("**Division(s)**")
    with col4:
        st.markdown("**Level(s)**")
    with col5:
        st.markdown("**Submitted By**")
    with col6:
        st.markdown("**Avg Score**")
    with col7:
        st.markdown("**Date**")

    st.markdown("---")

    # Render each file row
    for idx, row in files_df.iterrows():
        file_path = row['FILE_PATH']
        filename = file_path.split('/')[-1] if '/' in file_path else file_path

        col0, col1, col2, col3, col4, col5, col6, col7 = st.columns([0.4, 2.2, 0.6, 1, 1, 1.8, 0.8, 0.8])

        # Checkbox for selection
        with col0:
            checkbox_key = f"excel_file_cb_{idx}"
            is_selected = file_path in st.session_state.excel_file_selected_items

            def make_file_checkbox_callback(fp, cb_key):
                def callback():
                    if st.session_state.get(cb_key, False):
                        st.session_state.excel_file_selected_items.add(fp)
                    else:
                        st.session_state.excel_file_selected_items.discard(fp)
                return callback

            st.checkbox(
                "",
                value=is_selected,
                key=checkbox_key,
                on_change=make_file_checkbox_callback(file_path, checkbox_key),
                label_visibility="collapsed"
            )

        # File name with expand button
        with col1:
            # Truncate long filenames
            display_name = filename if len(filename) <= 35 else filename[:32] + "..."

            # Use expander-style button
            is_expanded = st.session_state.excel_file_expanded == file_path
            expand_icon = "▼" if is_expanded else "▶"

            if st.button(
                f"{expand_icon} {display_name}",
                key=f"excel_file_expand_{idx}",
                use_container_width=True,
                help=filename if len(filename) > 35 else None
            ):
                if is_expanded:
                    st.session_state.excel_file_expanded = None
                else:
                    st.session_state.excel_file_expanded = file_path
                st.rerun()

        # Item count
        with col2:
            st.write(f"📝 {row['ITEM_COUNT']}")

        # Divisions
        with col3:
            divisions = row.get('DIVISIONS', 'Unknown')
            # Truncate if multiple divisions
            if len(divisions) > 15:
                st.write(f"{divisions[:12]}...")
            else:
                st.write(divisions)

        # Hierarchy levels
        with col4:
            levels = row.get('HIERARCHY_LEVELS', '')
            # Simplify level display
            if 'CID Level' in levels:
                # Extract just the numbers
                import re
                level_nums = re.findall(r'CID Level (\d+)', levels)
                if level_nums:
                    st.write(f"CID L{','.join(level_nums)}")
                else:
                    st.write(levels[:15] + "..." if len(levels) > 15 else levels)
            else:
                st.write(levels[:15] + "..." if len(levels) > 15 else levels)

        # Submitted by
        with col5:
            submitted_by = row.get('SUBMITTED_BY', '') or ''
            if submitted_by:
                # Truncate email
                if len(submitted_by) > 18:
                    st.write(f"{submitted_by[:15]}...")
                else:
                    st.write(submitted_by)
            else:
                st.write("—")

        # Average proposed score
        with col6:
            avg_score = row.get('AVG_PROPOSED_SCORE')
            if pd.notna(avg_score) and avg_score is not None:
                score_val = float(avg_score)
                if score_val >= 62.5:
                    st.success(f"⬆ {score_val:.1f}%")
                elif score_val >= 50:
                    st.warning(f"➡ {score_val:.1f}%")
                else:
                    st.error(f"⬇ {score_val:.1f}%")
            else:
                st.write("—")

        # Date
        with col7:
            latest_change = row.get('LATEST_CHANGE')
            if latest_change is not None and pd.notna(latest_change):
                submission_date = pd.to_datetime(latest_change)
                if hasattr(submission_date, 'tz') and submission_date.tz is not None:
                    submission_date = submission_date.replace(tzinfo=None)
                try:
                    time_diff = pd.Timestamp.now() - submission_date
                    if time_diff.days == 0:
                        st.write("Today")
                    elif time_diff.days == 1:
                        st.write("1d ago")
                    elif time_diff.days < 7:
                        st.write(f"{time_diff.days}d")
                    else:
                        st.write(f"{submission_date.strftime('%d/%m')}")
                except TypeError:
                    st.write(f"{submission_date.strftime('%d/%m')}")
            else:
                st.write("—")

        # Expanded details - show items in this file
        if st.session_state.excel_file_expanded == file_path:
            with st.container():
                st.markdown(f"**Items in {filename}:**")

                # Get items for this file
                items_df = change_service.get_items_for_file(file_path)

                if not items_df.empty:
                    # Calculate scores using the same method as Validate Items tab
                    identifiers = items_df['IDENTIFIER'].tolist()
                    hierarchy_models = items_df['HIERARCHY_MODEL'].tolist()
                    scores_df = change_service.calculate_proposed_scores(identifiers, hierarchy_models)

                    # Merge scores to items
                    if not scores_df.empty:
                        items_df = items_df.merge(
                            scores_df[['IDENTIFIER', 'PROPOSED_SCORE']],
                            on='IDENTIFIER',
                            how='left'
                        )
                        items_df['CURRENT_SCORE'] = items_df['PROPOSED_SCORE']
                    else:
                        items_df['CURRENT_SCORE'] = None

                    # Display as a compact table
                    display_df = items_df[['IDENTIFIER', 'DIVISION', 'HIERARCHY_LEVEL', 'CURRENT_SCORE']].copy()
                    display_df.columns = ['Identifier', 'Division', 'Level', 'Score']
                    display_df['Score'] = display_df['Score'].apply(lambda x: f"{x:.1f}%" if pd.notna(x) else "N/A")

                    st.dataframe(
                        display_df,
                        use_container_width=True,
                        hide_index=True,
                        height=min(len(display_df) * 35 + 38, 300)  # Cap height at 300px
                    )
                else:
                    st.info("No items found for this file.")

                st.markdown("---")


def render_quick_validation_tab(change_service, scope, user_email, is_admin):
    """
    Quick Validation mode - flat table view for fast bulk validation.
    Shows all pending items in a simple table with checkboxes for bulk approve/reject.
    """
    st.subheader("⚡ Quick Validation")
    st.markdown("**Search and validate pending entries** using filters. Select items and bulk approve or reject.")

    # Check if user can validate
    if not scope.get('can_validate', False) and not is_admin:
        st.warning("You don't have validation permissions.")
        return

    # Filters - matching admin tab layout
    col1, col2 = st.columns(2)

    with col1:
        file_filter = st.text_input(
            "File name (contains)",
            key="quick_validation_file_filter",
            placeholder="e.g., Aztec & Navigator",
            help="Filter by file name. Leave empty to skip this filter."
        )

        user_filter = st.text_input(
            "User email (contains)",
            key="quick_validation_user_filter",
            placeholder="e.g., fabian.schwab",
            help="Filter by user who submitted the changes. Leave empty to skip this filter."
        )

    with col2:
        identifier_filter = st.text_input(
            "Identifier (exact or contains)",
            key="quick_validation_identifier_filter",
            placeholder="e.g., 9AAC132062",
            help="Filter by identifier. Leave empty to skip this filter."
        )

        date_filter = st.date_input(
            "Upload date (specific day)",
            value=None,
            key="quick_validation_date_filter",
            help="Filter by specific upload date. Leave empty to skip this filter."
        )

    # Hierarchy filters and Division
    col1, col2, col3 = st.columns(3)

    with col1:
        hierarchy_model_options = ["All", "Product Line (GPID)", "Offering Tree (CID)"]
        hierarchy_model_filter = st.selectbox(
            "Hierarchy Model",
            options=hierarchy_model_options,
            key="quick_validation_hierarchy_model",
            help="Filter by hierarchy model type."
        )

    with col2:
        # Dynamic hierarchy level options based on model selection
        if hierarchy_model_filter == "Product Line (GPID)":
            level_options = ["All", "GP ID", "Product Line 2", "Product Line 1", "Product Group", "Division"]
        elif hierarchy_model_filter == "Offering Tree (CID)":
            level_options = ["All", "CID Level 5", "CID Level 4", "CID Level 3", "CID Level 2", "CID Level 1"]
        else:
            # All models - show all levels
            level_options = ["All", "GP ID", "Product Line 2", "Product Line 1", "Product Group", "Division",
                           "CID Level 5", "CID Level 4", "CID Level 3", "CID Level 2", "CID Level 1"]

        hierarchy_level_filter = st.selectbox(
            "Hierarchy Level",
            options=level_options,
            key="quick_validation_hierarchy_level",
            help="Filter by hierarchy level."
        )

    with col3:
        # Division dropdown using user's allowed divisions
        allowed_divisions = scope.get('allowed_divisions', [])
        if allowed_divisions == ['All'] or is_admin:
            # Admin or user with 'All' access - show all known divisions
            division_options = ["All", "DMPC", "ELBA", "ELGM", "ELGR", "ELIP", "ELIS", "ELPC", "ELSC", "ELSE",
                              "ELSB", "ELSO", "ELSP", "EMAB", "EMHC", "EMIC", "EMOB", "IABA", "IACO", "IAEN",
                              "IAMA", "IAMP", "IAPI", "IASC", "IASU", "IATU", "MOBA", "MODR", "MOIM", "MOLM",
                              "MOMG", "MONB", "MONM", "MOPT", "MOSC", "MOSD", "MOSE", "MOTR", "PAPI", "PASV",
                              "PGCO", "PGGA", "PGGB", "PGGI", "PGHV", "PGJV", "PGRE", "PGSC", "PGSU", "PGTR",
                              "RABA", "RAMA", "RARO", "RASC", "ZCCI", "ZCCO", "ZCGS", "ZCHV", "ZCIA", "ZCJV",
                              "ZCMO", "ZCPG", "ZCRE", "ZCRO", "ZCSP", "ZCVA"]
        else:
            # User with specific divisions - show only their allowed divisions
            division_options = ["All"] + sorted(allowed_divisions) if allowed_divisions else ["All"]

        division_filter = st.selectbox(
            "Division",
            options=division_options,
            key="quick_validation_division_filter",
            help="Filter by division. Only works for entries with division stored."
        )

    # Search button
    if st.button("🔍 Search Pending Entries", key="quick_validation_search"):
        results = _search_pending_validations(
            change_service,
            file_name=file_filter if file_filter else None,
            user_email=user_filter if user_filter else None,
            identifier=identifier_filter if identifier_filter else None,
            upload_date=date_filter,
            hierarchy_model=hierarchy_model_filter if hierarchy_model_filter != "All" else None,
            hierarchy_level=hierarchy_level_filter if hierarchy_level_filter != "All" else None,
            division=division_filter if division_filter != "All" else None
        )
        st.session_state.quick_validation_results = results
        st.session_state.quick_validation_selected = set()

    # Display results
    if 'quick_validation_results' in st.session_state:
        results = st.session_state.quick_validation_results

        if results is not None and not results.empty:
            st.success(f"Found **{len(results):,}** pending entries (max 500)")

            # Show the dataframe
            st.dataframe(results, use_container_width=True, hide_index=True)

            # Action buttons
            st.markdown("---")
            st.markdown("**Actions:**")

            # Comment input
            validation_comment = st.text_input(
                "Validation comment (optional)",
                key="quick_validation_comment",
                placeholder="Add a comment for all matching items..."
            )

            col1, col2 = st.columns(2)

            with col1:
                if st.button("✅ Approve All Matching", type="primary", key="quick_validation_approve"):
                    st.session_state.quick_validation_action = "approve"

            with col2:
                if st.button("❌ Reject All Matching", key="quick_validation_reject"):
                    st.session_state.quick_validation_action = "reject"

            # Confirmation section
            if 'quick_validation_action' in st.session_state:
                action = st.session_state.quick_validation_action
                total_changes = results['CHANGE_COUNT'].sum() if 'CHANGE_COUNT' in results.columns else len(results)
                unique_identifiers = results['IDENTIFIER'].nunique()

                if action == "approve":
                    st.warning(f"This will **approve** {unique_identifiers:,} identifiers ({total_changes:,} total changes)")
                    confirm = st.checkbox("I confirm I want to approve these entries", key="quick_val_confirm_approve")
                    if confirm:
                        if st.button("Confirm Approval", type="primary", key="quick_val_do_approve"):
                            _execute_quick_bulk_validation(
                                change_service,
                                results,
                                approved=True,
                                user_email=user_email,
                                comment=validation_comment,
                                file_filter=file_filter,
                                user_filter=user_filter,
                                identifier_filter=identifier_filter,
                                date_filter=date_filter
                            )
                            _clear_quick_validation_state()
                            st.rerun()

                elif action == "reject":
                    st.warning(f"This will **reject** {unique_identifiers:,} identifiers ({total_changes:,} total changes)")
                    confirm = st.checkbox("I confirm I want to reject these entries", key="quick_val_confirm_reject")
                    if confirm:
                        if st.button("Confirm Rejection", key="quick_val_do_reject"):
                            _execute_quick_bulk_validation(
                                change_service,
                                results,
                                approved=False,
                                user_email=user_email,
                                comment=validation_comment,
                                file_filter=file_filter,
                                user_filter=user_filter,
                                identifier_filter=identifier_filter,
                                date_filter=date_filter
                            )
                            _clear_quick_validation_state()
                            st.rerun()

        elif results is not None:
            st.info("No pending entries found matching the filters.")


def _search_pending_validations(change_service, file_name=None, user_email=None, identifier=None, upload_date=None,
                                 hierarchy_model=None, hierarchy_level=None, division=None):
    """Search pending validation entries with filters - simple query matching admin tab"""
    try:
        conditions = ["IS_VALIDATED IS NULL", "(APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)"]
        params = []

        if file_name:
            conditions.append("FILE_PATH LIKE ?")
            params.append(f"%{file_name}%")

        if user_email:
            conditions.append("USER_EMAIL LIKE ?")
            params.append(f"%{user_email}%")

        if identifier:
            conditions.append("IDENTIFIER LIKE ?")
            params.append(f"%{identifier}%")

        if upload_date:
            conditions.append("DATE(CHANGE_TIMESTAMP) = ?")
            params.append(str(upload_date))

        if hierarchy_model:
            conditions.append("HIERARCHY_MODEL = ?")
            params.append(hierarchy_model)

        if hierarchy_level:
            conditions.append("HIERARCHY_LEVEL = ?")
            params.append(hierarchy_level)

        if division:
            conditions.append("DIVISION LIKE ?")
            params.append(f"%{division}%")

        where_clause = " AND ".join(conditions)

        query = f"""
        SELECT
            FILE_PATH,
            IDENTIFIER,
            HIERARCHY_MODEL,
            HIERARCHY_LEVEL,
            USER_EMAIL,
            DIVISION,
            DATE(CHANGE_TIMESTAMP) as UPLOAD_DATE,
            COUNT(*) as CHANGE_COUNT,
            MIN(CHANGE_TIMESTAMP) as FIRST_CHANGE,
            MAX(CHANGE_TIMESTAMP) as LAST_CHANGE
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
        WHERE {where_clause}
        GROUP BY FILE_PATH, IDENTIFIER, HIERARCHY_MODEL, HIERARCHY_LEVEL, USER_EMAIL, DIVISION, DATE(CHANGE_TIMESTAMP)
        ORDER BY UPLOAD_DATE DESC, FILE_PATH, IDENTIFIER
        LIMIT 500
        """

        return change_service.session.sql(query, params).to_pandas()
    except Exception as e:
        logger.error("Failed to search pending validations", exception=e)
        st.error(f"Search error: {str(e)}")
        return None


def _clear_quick_validation_state():
    """Clear quick validation session state"""
    if 'quick_validation_results' in st.session_state:
        del st.session_state.quick_validation_results
    if 'quick_validation_action' in st.session_state:
        del st.session_state.quick_validation_action
    if 'quick_validation_selected' in st.session_state:
        del st.session_state.quick_validation_selected


def _execute_quick_bulk_validation(change_service, results, approved, user_email, comment,
                                    file_filter=None, user_filter=None, identifier_filter=None, date_filter=None):
    """Execute bulk validation for all matching entries"""
    try:
        # Build conditions to match the search
        conditions = ["IS_VALIDATED IS NULL", "(APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)"]
        params = []

        if file_filter:
            conditions.append("FILE_PATH LIKE ?")
            params.append(f"%{file_filter}%")

        if user_filter:
            conditions.append("USER_EMAIL LIKE ?")
            params.append(f"%{user_filter}%")

        if identifier_filter:
            conditions.append("IDENTIFIER LIKE ?")
            params.append(f"%{identifier_filter}%")

        if date_filter:
            conditions.append("DATE(CHANGE_TIMESTAMP) = ?")
            params.append(str(date_filter))

        where_clause = " AND ".join(conditions)

        with st.spinner(f"{'Approving' if approved else 'Rejecting'} entries..."):
            if approved:
                # For approval, collect all change IDs and use validate_changes
                # (same method used by Validate Items tab)
                all_change_ids = []
                validation_comment = comment or "Quick bulk approval"

                # Get all pending change IDs for all matching identifiers
                identifiers = results['IDENTIFIER'].unique().tolist()
                for identifier in identifiers:
                    change_ids_query = """
                    SELECT CHANGE_ID
                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
                    WHERE IDENTIFIER = ?
                      AND IS_VALIDATED IS NULL
                      AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
                    """
                    change_ids_df = change_service.session.sql(change_ids_query, [identifier]).to_pandas()
                    if not change_ids_df.empty:
                        all_change_ids.extend(change_ids_df['CHANGE_ID'].tolist())

                if all_change_ids:
                    # Use validate_changes - same method as Validate Items tab
                    # This handles both validation AND application in one call
                    if change_service.validate_changes(all_change_ids, True, validation_comment):
                        st.success(f"Successfully approved {len(identifiers)} identifiers ({len(all_change_ids)} changes)")
                    else:
                        st.error(f"Failed to approve changes")
                else:
                    st.warning("No pending changes found for the selected identifiers")

            else:
                # For rejection, we can do a bulk UPDATE
                validation_comment = comment or "Quick bulk rejection"
                update_query = f"""
                UPDATE PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
                SET IS_VALIDATED = FALSE,
                    VALIDATION_USER_EMAIL = ?,
                    CHANGE_VALIDATION_TIMESTAMP = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
                    VALIDATION_COMMENT = ?
                WHERE {where_clause}
                """

                update_params = [user_email, validation_comment] + params
                change_service.session.sql(update_query, update_params).collect()
                st.success("Successfully rejected matching entries")

    except Exception as e:
        logger.error("Failed to execute quick bulk validation", exception=e)
        st.error(f"Error: {str(e)}")
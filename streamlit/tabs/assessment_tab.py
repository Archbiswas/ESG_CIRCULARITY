"""
Assessment Tab Module
Handles circularity assessment calculations and display
"""

import streamlit as st
import pandas as pd
from datetime import datetime
import utils
from snowflake.snowpark.context import get_active_session
from SERVICES import ChangeLogService
from config import KPI_DEFINITIONS
from SERVICES.logging_service import logger


def save_assessment_results(identifier, hierarchy_level, hierarchy_model="Product Line (GPID)"):
    """Save assessment results to database"""

    # Check if we have assessment results to save
    if not st.session_state.get('assessment_results'):
        st.error("No assessment results to save")
        return False

    # Check if this assessment is based on data already in the change log
    has_pending_changes = st.session_state.get('assessment_has_pending_changes', False)

    if has_pending_changes:
        # Don't show submission form - data is already submitted for validation
        st.markdown("---")
        st.success("**✅ Assessment Complete!**")
        st.info("""
        📋 **Note:** This assessment is based on data already submitted for validation.

        🎯 **You're all done!** The changes shown above are already pending validation by a validator.

        💡 No further action needed from you at this time.
        """)
        return False

    # Get the assessment results
    assessment_results = st.session_state.assessment_results

    # Extract KPI data with standardized method
    kpi_data = extract_kpi_data(assessment_results)

    # Add assessment metadata
    kpi_data['ASSESSMENT_STATUS'] = 'Direct'
    kpi_data['ASSESSMENT_HIERARCHY_LEVEL'] = hierarchy_level

    # Determine if we should inherit to children
    # Import config for dynamic deepest level checking
    from config import GPID_HIERARCHY_LEVELS, CID_HIERARCHY_LEVELS
    gpid_deepest = list(GPID_HIERARCHY_LEVELS.keys())[-1]  # "GP ID"
    cid_deepest = CID_HIERARCHY_LEVELS[-1]  # "CID Level 8"

    inherit_to_children = False
    if hierarchy_level not in [gpid_deepest, cid_deepest]:
        inherit_to_children = st.checkbox(
            "📊 Propagate to child items",
            value=True,
            help="Apply this assessment to all child products",
            key="save_inherit_checkbox"
        )

    # User comment for 4-eye principle
    user_comment = st.text_area(
        "Justification for this assessment (required for validation)",
        placeholder="Please explain the reasoning behind this assessment...",
        help="This comment will be reviewed by validators as part of the 4-eye principle"
    )

    # Check if we just submitted (to prevent rerun loop)
    if st.session_state.get('assessment_just_submitted'):
        st.success(f"✅ Assessment submitted for validation!")

        # Show different messages based on whether user has access to Validation tab
        is_validator = st.session_state.get('is_validator', False)

        if is_validator:
            st.info("🔍 Your changes are now awaiting validation. Check the **🔍 Validation** tab for status updates.")
        else:
            st.info("🔍 Your changes are now awaiting validation by a validator.")
            st.info("💡 You can view your pending validations count in the **📊 Reports** tab, or run a new assessment above.")

        # Clear the flag and results
        st.session_state.assessment_just_submitted = False
        st.session_state.assessment_results = None

        return True

    # Save button - moved outside to avoid double button issue
    if st.button("💾 Submit for Validation", type="primary", use_container_width=True, key=f"submit_validation_{identifier}"):
        if not user_comment or len(user_comment.strip()) < 10:
            st.error("Please provide a meaningful justification (at least 10 characters)")
            st.stop()

        # Use a status container for detailed progress
        status_placeholder = st.empty()

        with st.spinner("📝 Submitting assessment for validation..."):
            try:
                # Step 1: Initialize services
                status_placeholder.info("🔧 Step 1/4: Initializing change log service...")
                if 'change_log_service' not in st.session_state:
                    session = get_active_session()
                    st.session_state.change_log_service = ChangeLogService(session)

                change_service = st.session_state.change_log_service

                # Step 2: Load current data
                status_placeholder.info("📊 Step 2/4: Loading current assessment data...")
                current_data = st.session_state.data_service.get_data(
                    identifier, hierarchy_level, hierarchy_model
                )

                # Step 3: Compare and log changes
                status_placeholder.info(f"🔍 Step 3/4: Comparing {len(kpi_data)} field(s) for changes...")
                changes_submitted = 0
                for field, new_value in kpi_data.items():
                    if field in ['ASSESSMENT_STATUS', 'ASSESSMENT_HIERARCHY_LEVEL']:
                        continue  # Skip metadata fields

                    old_value = None
                    if not current_data.empty and field in current_data.columns:
                        old_value = current_data.iloc[0][field] if not pd.isna(current_data.iloc[0][field]) else None

                    # Only log if there's actually a change
                    if old_value != new_value:
                        change_id = change_service.add_change_to_log(
                            hierarchy_model=hierarchy_model,
                            hierarchy_level=hierarchy_level,
                            identifier=identifier,
                            field_updated=field,
                            old_value=old_value,
                            new_value=new_value,
                            user_comment=user_comment,
                            assessment_type="Direct Assessment"
                        )
                        if change_id:
                            changes_submitted += 1

                # Step 4: Finalize
                status_placeholder.info(f"✅ Step 4/4: Finalizing submission ({changes_submitted} change(s))...")
                status_placeholder.empty()  # Clear status after completion

                if changes_submitted > 0:
                    # Set flag and rerun to show success message
                    st.session_state.assessment_just_submitted = True
                    st.balloons()
                    st.rerun()
                else:
                    st.warning("⚠️ No changes detected - assessment matches current validated data. Nothing was submitted for validation.")

                return True

            except Exception as e:
                st.error(f"Error submitting assessment: {str(e)}")
                # Log error for debugging
                import traceback
                st.error(f"Debug info: {traceback.format_exc()}")
                return False

def extract_kpi_data(assessment_results):
    """Standardized method to extract KPI data from assessment results"""
    # First check if kpi_data is already present
    if 'kpi_data' in assessment_results and assessment_results['kpi_data']:
        return assessment_results['kpi_data']

    # Otherwise extract from category results using centralized definitions
    category_results = assessment_results.get('category_results', {})
    kpi_data = {}

    # Use centralized KPI definitions to map categories to KPI IDs
    for kpi_id, kpi_config in KPI_DEFINITIONS.items():
        category = kpi_config['category']
        kpi_data[kpi_id] = 1 if category_results.get(category, {}).get('met', False) else 0

    # Add summary fields
    kpis_fulfilled = assessment_results.get('kpis_fulfilled', 0)
    kpi_data.update({
        'KPIs_fulfilled': kpis_fulfilled,
        'KPI_Ratio': kpis_fulfilled / len(KPI_DEFINITIONS)
    })

    # Also include any additional fields from the assessment
    for key, value in assessment_results.items():
        if key not in ['category_results', 'kpi_data', 'kpis_fulfilled'] and not key.startswith('_'):
            if key.startswith('KPI') or key in ['KPIs_fulfilled', 'KPI_Ratio']:
                kpi_data[key] = value

    return kpi_data

def render_batch_assessment(identifiers_list, hierarchy_level, hierarchy_model="Product Line (GPID)"):
    """Render batch assessment for multiple identifiers"""
    st.markdown("### 🔄 Batch Assessment Mode")
    st.info(f"This will run assessments for all {len(identifiers_list)} identifier(s) sequentially.")

    # Show identifiers
    with st.expander(f"📋 View {len(identifiers_list)} Identifier(s)", expanded=False):
        for i, id in enumerate(identifiers_list, 1):
            st.write(f"{i}. {id}")

    # Batch assessment button
    if st.button("🎯 Run Batch Assessment", type="primary", use_container_width=True):
        st.markdown("### 📊 Processing Assessments...")

        progress_bar = st.progress(0)
        status_text = st.empty()

        successful_assessments = []
        failed_assessments = []

        # Process each identifier
        for i, identifier in enumerate(identifiers_list):
            progress = (i + 1) / len(identifiers_list)
            progress_bar.progress(progress)
            status_text.info(f"🎯 Processing {i + 1}/{len(identifiers_list)}: **{identifier}**")

            # Create expander for each assessment
            with st.expander(f"{'✅' if i == 0 else '⏳'} {identifier}", expanded=(i == 0)):
                try:
                    # Run assessment for this identifier with visible spinner
                    with st.spinner(f"🔄 Calculating assessment for {identifier}..."):
                        run_assessment_with_inheritance(identifier, hierarchy_level, hierarchy_model)

                    if st.session_state.get('assessment_results'):
                        successful_assessments.append(identifier)

                        # Show compact results
                        results = st.session_state.assessment_results
                        if 'circularity_score' in results:
                            st.metric("Circularity Score", f"{results['circularity_score']:.1f}%")
                    else:
                        st.warning(f"⚠️ Assessment returned no results")
                        failed_assessments.append(identifier)

                except Exception as e:
                    st.error(f"❌ Assessment failed: {str(e)}")
                    failed_assessments.append(identifier)
                    logger.error(f"Batch assessment failed for {identifier}", exception=e)

        # Final summary
        progress_bar.progress(1.0)
        status_text.text("✅ Batch processing complete!")

        st.markdown("### 📈 Batch Assessment Summary")

        col1, col2 = st.columns(2)
        with col1:
            if successful_assessments:
                st.success(f"✅ **{len(successful_assessments)} successful:**")
                for id in successful_assessments[:5]:
                    st.write(f"  • {id}")
                if len(successful_assessments) > 5:
                    st.write(f"  ... and {len(successful_assessments)-5} more")

        with col2:
            if failed_assessments:
                st.error(f"❌ **{len(failed_assessments)} failed:**")
                for id in failed_assessments:
                    st.write(f"  • {id}")

        # Show detailed KPI results (since all items have same data from Excel)
        if successful_assessments and st.session_state.get('assessment_results'):
            st.markdown("---")
            st.markdown("### 🎯 Assessment Results")
            st.info(f"📋 All {len(successful_assessments)} items have the same data, showing results for representative item: **{successful_assessments[0]}**")

            results = st.session_state.assessment_results

            # Display circularity score
            if 'circularity_score' in results:
                col1, col2, col3 = st.columns([1, 1, 1])
                with col1:
                    score = results['circularity_score']
                    kpis_met = results.get('kpis_fulfilled', 0)
                    st.metric(
                        "Circularity Score",
                        f"{score:.1f}%",
                        help=f"{kpis_met}/8 KPIs fulfilled"
                    )
                with col2:
                    st.metric("KPIs Fulfilled", f"{kpis_met}/8")
                with col3:
                    if score >= 62.5:
                        st.success("🌟 Excellent")
                    elif score >= 50:
                        st.warning("⭐ Good")
                    else:
                        st.info("📊 In Progress")

            # Display graphical category performance (like single assessment)
            st.markdown("---")
            render_category_breakdown(results)

            # Show detailed KPI breakdown (same format as single product assessment)
            render_detailed_results(results)

        if not failed_assessments:
            st.balloons()

            # Check if this assessment is based on data already in the change log
            has_pending_changes = st.session_state.get('assessment_has_pending_changes', False)

            # Add submission functionality for batch assessments
            st.markdown("---")

            # If data is already from change log, don't show submission form
            if has_pending_changes:
                st.markdown("### ✅ Assessment Complete")
                st.success("**Assessment results calculated successfully!**")
                st.info("""
                📋 **Note:** This assessment is based on data already submitted for validation.

                🎯 **You're all done!** The changes shown above are already pending validation by a validator.

                💡 No further action needed from you at this time.
                """)
            else:
                # Original submission logic for new assessments
                st.markdown("### 💾 Submit Batch for Validation")

                # Check if already submitted
                if st.session_state.get('batch_assessment_just_submitted', False):
                    st.success("✅ **Batch submission successful!**")

                    # Show what was submitted
                    last_comment = st.session_state.get('last_batch_comment', 'N/A')
                    last_changes = st.session_state.get('last_batch_changes', 0)

                    with st.expander("📋 Submission Details"):
                        st.write(f"**Changes submitted:** {last_changes}")
                        st.write(f"**Your comment:** {last_comment}")
                        st.caption("This comment is saved in T_CIRCULARITY_CHANGE_LOG.USER_COMMENT and will be visible to validators.")

                    is_validator = st.session_state.get('is_validator', False)
                    if is_validator:
                        st.info("🔍 Your changes are now awaiting validation. Check the **🔍 Validation** tab for status updates.")
                    else:
                        st.info("🔍 Your changes are now awaiting validation by a validator.")
                        st.info("💡 You can view your pending validations count in the **📊 Reports** tab, or run a new assessment above.")

                    # Clear flags and stop to prevent form from showing
                    st.session_state.batch_assessment_just_submitted = False
                    st.session_state.assessment_results = None
                    st.stop()

            # Only show form if assessment results still exist AND no pending changes (prevents reset on page reload)
            if st.session_state.get('assessment_results') and not has_pending_changes:
                st.info(f"""
                📋 **Ready to submit {len(successful_assessments)} assessment(s) for validation**

                Please review the scores above and provide a justification for this batch submission.
                """)

                # Use a form to ensure values are preserved on button click
                with st.form(key="batch_submission_form"):
                    user_comment = st.text_area(
                        "Justification/Comment (required, min. 10 characters):",
                        placeholder="Example: Batch assessment for new product line, all items share same circularity characteristics...",
                        help="Explain why you're submitting these assessments"
                    )

                    submitted = st.form_submit_button("💾 Submit Batch for Validation", type="primary", use_container_width=True)

                if submitted:
                    # Debug: Always show what was captured from form
                    st.success(f"✅ Form submitted! Captured comment: '{user_comment}' (length: {len(user_comment)})")

                    if not user_comment or len(user_comment.strip()) < 10:
                        st.error("Please provide a meaningful justification (at least 10 characters)")
                        st.stop()

                    # Additional validation
                    if user_comment.strip() != user_comment:
                        st.warning(f"Note: Leading/trailing whitespace will be trimmed")
                        user_comment = user_comment.strip()

                    status_placeholder = st.empty()

                    with st.spinner(f"📝 Submitting {len(successful_assessments)} assessments for validation..."):
                        try:
                            # Initialize change log service
                            status_placeholder.info("🔧 Step 1/3: Initializing change log service...")
                            if 'change_log_service' not in st.session_state:
                                session = get_active_session()
                                st.session_state.change_log_service = ChangeLogService(session)

                            change_service = st.session_state.change_log_service

                            # Get KPI data from results
                            results = st.session_state.assessment_results
                            kpi_data = extract_kpi_data(results)

                            hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')
                            hierarchy_level = results.get('hierarchy_level', 'GP ID')

                            # Submit changes for all successful items
                            status_placeholder.info(f"📊 Step 2/3: Submitting changes for {len(successful_assessments)} items...")
                            total_changes = 0

                            for idx, identifier in enumerate(successful_assessments):
                                # Load current data for this item
                                current_data = st.session_state.data_service.get_data(
                                    identifier, hierarchy_level, hierarchy_model
                                )

                                # Log changes for this item
                                changes_for_item = 0
                                for field, new_value in kpi_data.items():
                                    if field in ['ASSESSMENT_STATUS', 'ASSESSMENT_HIERARCHY_LEVEL']:
                                        continue

                                    old_value = None
                                    if not current_data.empty and field in current_data.columns:
                                        old_value = current_data.iloc[0][field] if not pd.isna(current_data.iloc[0][field]) else None

                                    if old_value != new_value:
                                        change_id = change_service.add_change_to_log(
                                            hierarchy_model=hierarchy_model,
                                            hierarchy_level=hierarchy_level,
                                            identifier=identifier,
                                            field_updated=field,
                                            old_value=old_value,
                                            new_value=new_value,
                                            user_comment=user_comment,  # User's manual comment from form
                                            assessment_type="Batch Assessment",
                                            file_path=None  # Explicitly set to None (no file for manual batch assessment)
                                        )
                                        if change_id:
                                            changes_for_item += 1

                                total_changes += changes_for_item

                            # Finalize
                            status_placeholder.info(f"✅ Step 3/3: Finalizing submission ({total_changes} total changes)...")
                            status_placeholder.empty()

                            if total_changes > 0:
                                # Store the comment in session state for verification
                                st.session_state['last_batch_comment'] = user_comment
                                st.session_state['last_batch_changes'] = total_changes
                                st.session_state.batch_assessment_just_submitted = True
                                st.balloons()
                                st.rerun()
                            else:
                                st.warning("⚠️ No changes detected - assessments match current validated data. Nothing was submitted for validation.")

                        except Exception as e:
                            st.error(f"Error submitting batch assessment: {str(e)}")
                            import traceback
                            st.error(f"Debug info: {traceback.format_exc()}")
            else:
                st.info("ℹ️ Assessment results have been cleared. Run a new batch assessment to submit items for validation.")


def render_assessment_tab():
    """Main assessment tab renderer"""
    st.header("🎯 Circularity Assessment")

    # Explain the purpose of this tab
    with st.expander("ℹ️ What does this tab do?", expanded=False):
        st.markdown("""
        ### Dynamic Assessment Calculator

        This tab **calculates** your circularity assessment in real-time:

        - ✅ Loads data from database (validated assessments)
        - ✅ **Overlays pending changes** (not yet validated)
        - ✅ **Recalculates KPI scores** based on current field values
        - ✅ Shows a **preview** of what the assessment would be if pending changes are approved

        **Use this tab to:**
        - Calculate assessment for new or updated data
        - Preview the impact of your pending changes
        - Submit assessments for validation (4-eye principle)

        💡 **Tip:** To see only **officially validated** assessments (without pending changes), use the **📊 KPI Assessment Viewer** in the Reports tab.
        """)

    # Get current context from session state
    hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')
    
    if hierarchy_model == "Offering Tree (CID)":
        identifiers = st.session_state.get('cid_list', [])
        current_id = st.session_state.get('current_cid', '')
    else:
        identifiers = st.session_state.get('identifiers_list', [])
        current_id = st.session_state.get('current_identifier', '')
    
    if not identifiers:
        st.info("""
        📝 **No items selected for assessment**

        **To view an assessment:**
        1. Use the sidebar (left panel) to select hierarchy model and level
        2. Enter or select an identifier
        3. The assessment will appear automatically
        """)
        return
    
    # Get appropriate identifier based on model
    if hierarchy_model == "Offering Tree (CID)":
        identifier = st.session_state.get('current_cid')
        identifiers_list = st.session_state.get('cid_list', [])
        hierarchy_level = "CID"
    else:
        identifier = st.session_state.current_identifier
        hierarchy_level = st.session_state.current_hierarchy
        identifiers_list = st.session_state.get('identifiers_list', [])
    
    if not identifier:
        st.info("""
        ### 👈 Please make a selection in the sidebar

        **To run an assessment:**
        1. **Choose Hierarchy Model**: Product Line (GPID) or Offering Tree (CID)
        2. **Select Hierarchy Level**: Product Line 3, GP ID, CID, etc.
        3. **Pick an Identifier**: Choose from the dropdown
        4. Click **"Run Assessment"** button below

        💡 **Tip**: If you just uploaded an Excel file, select the identifier and level that was detected during upload.
        """)
        return

    # Check if multiple identifiers are available for batch assessment
    # If user uploaded Excel with multiple items, always show batch option regardless of sidebar setting
    assessment_mode = st.session_state.get('assessment_mode' if hierarchy_model == "Product Line (GPID)" else 'cid_assessment_mode', 'Single Item')
    has_multiple_items = len(identifiers_list) > 1

    if has_multiple_items:
        # Multiple items loaded - offer batch assessment
        st.subheader(f"📊 Multiple Items Loaded: {len(identifiers_list)} items")

        # Show guidance if sidebar is set to Single Item mode
        if assessment_mode == 'Single Item':
            st.info(f"""
            ℹ️ **You have {len(identifiers_list)} items loaded, but sidebar is in "Single Item" mode.**

            You can still use batch assessment below, or switch to "Multiple Items" mode in the sidebar for full flexibility.
            """)
        else:
            st.info(f"🔄 **Batch Mode Active**: You have {len(identifiers_list)} identifier(s) loaded. You can assess them all at once or individually.")

        # Always show batch assessment option when multiple items are loaded
        batch_mode = st.radio(
            "Assessment Mode",
            options=["Single Item Assessment", "Batch Assessment (All Items)"],
            index=1 if assessment_mode == 'Multiple Items' else 0,  # Default to batch if Multiple Items mode
            horizontal=True,
            key="batch_assessment_radio",
            help="Choose whether to assess all items at once or one at a time"
        )

        if batch_mode == "Batch Assessment (All Items)":
            render_batch_assessment(identifiers_list, hierarchy_level, hierarchy_model)
            return
        else:
            # Single item mode - continue with normal flow
            st.write(f"**Currently selected:** {identifier}")
    else:
        # Single item mode
        st.subheader(f"Assessment for: {hierarchy_model} - {identifier}")

    # Show current selection summary in a highlighted box
    with st.container():
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("📊 Hierarchy Model", hierarchy_model.replace("Product Line (GPID)", "GPID"))
        with col2:
            st.metric("📍 Assessment Level", hierarchy_level)
        with col3:
            st.metric("🎯 Identifier", identifier)

    # Show inheritance warning for non-GP ID levels
    if hierarchy_level != "GP ID" and hierarchy_model == "Product Line (GPID)":
        show_inheritance_warning(identifier, hierarchy_level)

    # Assessment controls
    render_assessment_controls(identifier, hierarchy_level, hierarchy_model)

    # Debug section
    render_debug_section(identifier, hierarchy_level, hierarchy_model)

    # Display results if available
    if st.session_state.assessment_results:
        render_assessment_results(st.session_state.assessment_results)

        # Save button after assessment
        save_assessment_results(identifier, hierarchy_level, hierarchy_model)


def show_inheritance_warning(identifier, hierarchy_level, hierarchy_model="Product Line (GPID)"):
    """Display inheritance information for hierarchy assessments"""
    
    if hierarchy_model == "Offering Tree (CID)":
        # For CID, get child CIDs
        child_cids = st.session_state.data_service.get_child_cids(identifier)
        child_count = len(child_cids)
        
        st.info(f"""
        🌳 **CID Hierarchy Assessment Mode**
        - Assessing CID: {identifier}
        - Will inherit to {child_count} child CIDs
        - KPI scores will be propagated to children
        """)
    else:
        # Existing GPID logic
        child_count = st.session_state.data_service.get_child_count(identifier, hierarchy_level)
        
        st.info(f"""
        📊 **Hierarchy Assessment Mode**
        - Assessing at: {hierarchy_level}
        - Will mark {child_count} child products as assessed
        - KPI scores will be inherited by all children
        - Detailed field values will NOT be overwritten
        """)

def render_assessment_controls(identifier, hierarchy_level, hierarchy_model="Product Line (GPID)"):
    """Render assessment control buttons"""
    col1, col2, col3 = st.columns([2, 2, 3])
    
    with col1:
        if st.button("🔄 Run Assessment", type="primary", use_container_width=True):
            run_assessment_with_inheritance(identifier, hierarchy_level, hierarchy_model)
    
    with col2:
        if hierarchy_level != "GP ID":
            save_mode = st.checkbox(
                "Save with inheritance", 
                value=True,
                help="Propagate KPI scores to all child products"
            )
            st.session_state.save_with_inheritance = save_mode


def run_assessment_with_inheritance(identifier, hierarchy_level, hierarchy_model="Product Line (GPID)"):
    """Execute assessment calculation with inheritance support"""
    # Check if we have Excel data stored
    if hasattr(st.session_state, 'excel_assessment_data'):
        with st.spinner("📊 Loading data from uploaded Excel file..."):
            data_dict = st.session_state.excel_assessment_data
            data = pd.DataFrame([data_dict])
        st.info("📊 **Data Source:** Recently uploaded Excel file (session data)")
        st.session_state.assessment_has_pending_changes = False  # Excel is new data, not pending changes
    else:
        # Get data based on hierarchy model
        if hierarchy_model == "Offering Tree (CID)":
            with st.spinner(f"📊 Loading CID data for {identifier}..."):
                # For CID, get CID assessment data from main table
                cid_data = st.session_state.data_service.get_cid_assessments(identifier)

                # Initialize change log service if needed
                if 'change_log_service' not in st.session_state:
                    from SERVICES.change_log_service import ChangeLogService
                    session = get_active_session()
                    st.session_state.change_log_service = ChangeLogService(session)

                # IMPORTANT: Check for pending changes for CIDs too!
                pending_changes = st.session_state.change_log_service.get_pending_changes_for_item(
                    identifier, hierarchy_model
                )

                if not pending_changes.empty:
                    # Overlay pending changes on top of existing CID data
                    if cid_data.empty:
                        # No main table data - create from scratch
                        reconstructed_data = {}
                        data_source = "Change log (pending validation)"
                    else:
                        # Main table data exists - start with it
                        reconstructed_data = cid_data.iloc[0].to_dict()
                        data_source = "Main table + Change log overlay (pending validation)"

                    # Overlay pending changes using utility function
                    from utils import overlay_pending_changes
                    reconstructed_data = overlay_pending_changes(reconstructed_data, pending_changes)

                    # Convert to DataFrame
                    data = pd.DataFrame([reconstructed_data])

                    # Split count: pending validation vs rejected
                    truly_pending = len(pending_changes[pending_changes['IS_VALIDATED'].isna()])
                    rejected_count = len(pending_changes[pending_changes['IS_VALIDATED'] == False])

                    if rejected_count > 0 and truly_pending > 0:
                        count_msg = f"{truly_pending} pending validation, {rejected_count} rejected"
                    elif rejected_count > 0:
                        count_msg = f"{rejected_count} rejected"
                    else:
                        count_msg = f"{truly_pending} pending validation"

                    st.info(f"📊 **Data Source:** {data_source} ({count_msg})")

                    # Set flag for display
                    st.session_state.assessment_has_pending_changes = True
                elif cid_data.empty:
                    st.error("No CID data available for assessment")
                    return
                else:
                    data = cid_data
                    st.info("📊 **Data Source:** V_CIRCULARITY_ASSESSMENTS_WITH_RLS (CID records)")
                    st.session_state.assessment_has_pending_changes = False
        else:
            with st.spinner(f"📊 Loading data for {identifier} from database..."):
                # Existing GPID logic
                data = st.session_state.data_service.get_data(identifier, hierarchy_level)

                # Always check for pending changes and overlay them on top of main table data
                # Initialize change log service if needed
                if 'change_log_service' not in st.session_state:
                    from SERVICES.change_log_service import ChangeLogService
                    session = get_active_session()
                    st.session_state.change_log_service = ChangeLogService(session)

                # Get pending changes for this identifier
                pending_changes = st.session_state.change_log_service.get_pending_changes_for_item(
                    identifier, hierarchy_model
                )

                if not pending_changes.empty:
                    # Overlay pending changes on top of existing data
                    if data.empty:
                        # No main table data - create from scratch
                        reconstructed_data = {}
                        data_source = "Change log (pending validation)"
                    else:
                        # Main table data exists - start with it
                        reconstructed_data = data.iloc[0].to_dict()
                        data_source = "Main table + Change log overlay (pending validation)"

                    # Overlay pending changes using utility function
                    from utils import overlay_pending_changes
                    reconstructed_data = overlay_pending_changes(reconstructed_data, pending_changes)

                    # Convert to DataFrame for assessment
                    data = pd.DataFrame([reconstructed_data])

                    # Split count: pending validation vs rejected
                    truly_pending = len(pending_changes[pending_changes['IS_VALIDATED'].isna()])
                    rejected_count = len(pending_changes[pending_changes['IS_VALIDATED'] == False])

                    if rejected_count > 0 and truly_pending > 0:
                        count_msg = f"{truly_pending} pending validation, {rejected_count} rejected"
                    elif rejected_count > 0:
                        count_msg = f"{rejected_count} rejected"
                    else:
                        count_msg = f"{truly_pending} pending validation"

                    st.info(f"📊 **Data Source:** {data_source} ({count_msg})")

                    # Set flag for display
                    st.session_state.assessment_has_pending_changes = True
                elif data.empty:
                    st.error("No data available for assessment")
                    return
                else:
                    st.info("📊 **Data Source:** V_CIRCULARITY_ASSESSMENTS_WITH_RLS (GPID records)")
                    st.session_state.assessment_has_pending_changes = False

    # Calculate assessment
    with st.spinner(f"🎯 Calculating circularity assessment for {identifier}..."):
        results = st.session_state.assessment_service.calculate_assessment(
            data, hierarchy_level
        )
        
        # Store results
        st.session_state.assessment_results = results
        
        # Clear Excel data after assessment
        if hasattr(st.session_state, 'excel_assessment_data'):
            del st.session_state.excel_assessment_data
        
        # Add metadata
        results['identifier'] = identifier
        results['hierarchy_level'] = hierarchy_level

        st.success("✅ Circularity scores calculated!")

        # Show child count if not GP ID level
        if hierarchy_level != "GP ID":
            child_count = st.session_state.data_service.get_child_count(identifier, hierarchy_level)
            if child_count > 0:
                st.info(f"📊 This assessment covers {child_count} child products")

        st.success("✅ Data validated - ready for submission")


def render_assessment_results(results):
    """Display assessment results with visual indicators"""
    st.divider()

    # Visual indicator that this includes pending changes
    if st.session_state.get('assessment_has_pending_changes', False):
        st.info("""
        **Preview Mode** - This assessment includes pending changes that are not yet validated.

        To see only validated data, use the **📊 KPI Assessment Viewer** in the Reports tab.
        """)

    # Overall metrics
    render_overall_metrics(results)
    
    # Category breakdown
    render_category_breakdown(results)
    
    # Detailed results
    render_detailed_results(results)

    # KPI Input Values Debug Section
    render_kpi_input_values(results)

    # Export options
    render_export_options(results)


def render_overall_metrics(results):
    """Display overall assessment metrics"""
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        score_color = "🟢" if results['score'] >= 60 else "🟡" if results['score'] >= 40 else "🔴"
        st.metric(
            "Overall Score",
            f"{score_color} {results['score']:.1f}%"
        )
    
    with col2:
        st.metric(
            "KPIs Fulfilled",
            f"{results['kpis_fulfilled']}/{results['total_kpis']}",
            delta=f"{(results['kpis_fulfilled']/results['total_kpis']*100):.0f}% completion"
        )
    
    with col3:
        st.metric("Assessment Level", results['hierarchy_level'])
    
    with col4:
        st.metric("Products Assessed", results.get('product_count', 1))


def render_category_breakdown(results):
    """Display category performance matrix"""
    st.markdown("### 📊 Category Performance")
    
    category_results = results.get('category_results', {})
    
    # Create a visual matrix
    cols = st.columns(4)
    for idx, (category, details) in enumerate(category_results.items()):
        col_idx = idx % 4
        with cols[col_idx]:
            render_category_card(category, details)


def render_category_card(category, details):
    """Render individual category performance card"""
    # Determine color and icon based on performance (binary: met or not met)
    if details['met']:
        color = "#28a745"  # Green
        icon = "✅"
    else:
        color = "#dc3545"  # Red
        icon = "❌"
    
    # Create card with custom styling
    st.markdown(f"""
    <div style="
        background: linear-gradient(135deg, {color}22, {color}11);
        border: 2px solid {color};
        border-radius: 10px;
        padding: 10px;
        margin: 5px 0;
        text-align: center;
    ">
        <h5 style="margin: 0;">{icon} {category}</h5>
        <h3 style="margin: 5px 0; color: {color};">{details['score']:.0f}%</h3>
        <small>{details['status']}</small>
    </div>
    """, unsafe_allow_html=True)


def render_detailed_results(results):
    """Display detailed assessment results"""
    with st.expander("📋 Detailed Results"):
        for category, details in results.get('category_results', {}).items():
            st.markdown(f"**{category}**")
            
            col1, col2, col3 = st.columns(3)
            with col1:
                st.write(f"Score: {details['score']:.1f}%")
            with col2:
                st.write(f"Status: {details['status']}")
            with col3:
                if 'value' in details:
                    st.write(f"Value: {details['value']}")
            
            if 'threshold' in details:
                st.write(f"Threshold: {details['threshold']}")
            
            st.divider()


def render_kpi_input_values(results):
    """Display exact Excel cell values used for each KPI assessment - for debugging"""
    with st.expander("🔍 KPI Input Values (Debug)"):
        st.markdown("**Excel Cell Values Used for Assessment**")
        st.caption("This section shows the exact values from the database/Excel that were used to calculate each KPI score. Use this to debug unexpected scores.")

        # Get identifier and hierarchy level from results
        identifier = results.get('identifier')
        hierarchy_level = results.get('hierarchy_level')

        if not identifier or not hierarchy_level:
            st.warning("Assessment identifier not found in results")
            return

        # Fetch the raw data from database
        try:
            data = st.session_state.data_service.get_data(identifier, hierarchy_level)

            if data.empty:
                st.error("No data found for this assessment")
                return

            # Convert to dict for easier access
            record = data.iloc[0].to_dict()

            # Display values for each KPI
            for kpi_id, kpi_config in KPI_DEFINITIONS.items():
                st.markdown(f"#### {kpi_id}: {kpi_config['name']}")

                kpi_type = kpi_config.get('type')
                excel_mapping = kpi_config.get('excel_mapping', {})

                if not excel_mapping:
                    st.caption("_No Excel mapping defined_")
                    continue

                # Create a table showing field -> Excel cell -> value
                debug_data = []

                if kpi_type == 'threshold':
                    # Show value and threshold
                    value_info = excel_mapping.get('value')
                    threshold_info = excel_mapping.get('threshold')

                    if value_info:
                        tab, cell = value_info
                        # Find corresponding database field
                        db_field = _find_db_field_for_excel_cell(tab, cell)
                        value = record.get(db_field, 'N/A')
                        debug_data.append({
                            "Field": "Value",
                            "Excel Cell": f"{tab}!{cell}",
                            "DB Field": db_field,
                            "Value": value
                        })

                    if threshold_info:
                        tab, cell = threshold_info
                        db_field = _find_db_field_for_excel_cell(tab, cell)
                        value = record.get(db_field, 'N/A')
                        debug_data.append({
                            "Field": "Threshold",
                            "Excel Cell": f"{tab}!{cell}",
                            "DB Field": db_field,
                            "Value": value
                        })

                elif kpi_type == 'calculated':
                    # Show all material/weight fields
                    for field_name, cell_info in excel_mapping.items():
                        if isinstance(cell_info, tuple) and len(cell_info) == 2:
                            tab, cell = cell_info
                            db_field = _find_db_field_for_excel_cell(tab, cell)
                            value = record.get(db_field, 'N/A')
                            debug_data.append({
                                "Field": field_name,
                                "Excel Cell": f"{tab}!{cell}",
                                "DB Field": db_field,
                                "Value": value
                            })

                elif kpi_type in ['check', 'multi_check', 'any_check']:
                    # Show all fields that need to be checked
                    for field_name, cell_info in excel_mapping.items():
                        if isinstance(cell_info, tuple) and len(cell_info) == 2:
                            tab, cell = cell_info
                            db_field = _find_db_field_for_excel_cell(tab, cell)
                            value = record.get(db_field, 'N/A')
                            debug_data.append({
                                "Field": field_name,
                                "Excel Cell": f"{tab}!{cell}",
                                "DB Field": db_field,
                                "Value": value
                            })

                elif kpi_type == 'category_check':
                    # Show all category fields
                    for category_key, cell_list in excel_mapping.items():
                        if isinstance(cell_list, list):
                            for cell_info in cell_list:
                                if isinstance(cell_info, tuple) and len(cell_info) == 2:
                                    tab, cell = cell_info
                                    db_field = _find_db_field_for_excel_cell(tab, cell)
                                    value = record.get(db_field, 'N/A')
                                    debug_data.append({
                                        "Field": f"{category_key} - {cell}",
                                        "Excel Cell": f"{tab}!{cell}",
                                        "DB Field": db_field,
                                        "Value": value
                                    })

                # Display as DataFrame
                if debug_data:
                    df = pd.DataFrame(debug_data)
                    st.dataframe(df, use_container_width=True, hide_index=True)

                    # Show the KPI result - use category name, not KPI ID
                    category_name = kpi_config.get('category')
                    kpi_result = results.get('category_results', {}).get(category_name, {})
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        st.metric("Score", f"{kpi_result.get('score', 0):.1f}%")
                    with col2:
                        st.metric("Status", kpi_result.get('status', 'N/A'))
                    with col3:
                        met = kpi_result.get('met', False)
                        st.metric("Met", "✅ Yes" if met else "❌ No")
                else:
                    st.caption("_No input values to display_")

                st.divider()

        except Exception as e:
            st.error(f"Error fetching input values: {str(e)}")
            logger.error(f"Error in render_kpi_input_values: {str(e)}")


def _find_db_field_for_excel_cell(tab_name, cell_ref):
    """Find the database field name for a given Excel tab and cell reference"""
    from config import FIELD_MAPPING

    # Search through FIELD_MAPPING to find matching tab and cell
    for entry in FIELD_MAPPING:
        if len(entry) >= 3:
            field_tab, field_name, field_cell = entry[0], entry[1], entry[2]
            if field_tab == tab_name and field_cell == cell_ref:
                return field_name

    # If not found, return a placeholder
    return f"Unknown_{tab_name}_{cell_ref}"


def render_export_options(results):
    """Provide export options for assessment results"""
    st.markdown("### 💾 Export Results")
    
    col1, col2 = st.columns(2)
    
    with col1:
        # Convert to DataFrame for export
        with st.spinner("📥 Preparing Excel export..."):
            export_df = st.session_state.assessment_service.export_results(results)
            utils.create_download_button(
                export_df,
                f"assessment_{results['identifier']}_{datetime.now().strftime('%Y%m%d')}.xlsx"
            )
    
    with col2:
        # Option to copy assessment data
        if st.button("📋 Copy Assessment Summary"):
            summary = create_assessment_summary(results)
            st.text_area("Assessment Summary", summary, height=200)


def create_assessment_summary(results):
    """Create text summary of assessment results"""
    summary = f"""
CIRCULARITY ASSESSMENT SUMMARY
==============================
Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}
Hierarchy Level: {results['hierarchy_level']}
Identifier: {results['identifier']}

OVERALL RESULTS
--------------
Score: {results['score']:.1f}%
KPIs Met: {results['kpis_fulfilled']}/{results['total_kpis']}
Status: {results['status']}
Products Covered: {results.get('product_count', 1)}

CATEGORY BREAKDOWN
-----------------
"""
    
    for category, details in results.get('category_results', {}).items():
        status = "✅ MET" if details['met'] else "❌ NOT MET"
        summary += f"{category}: {details['score']:.1f}% - {status}\n"
    
    return summary


def render_debug_section(identifier, hierarchy_level, hierarchy_model):
    """Render debug section to analyze KPI calculations - only if debug mode enabled"""
    # Check if debug mode is enabled (admin only)
    if not st.session_state.get('debug_mode', False):
        return  # Don't show debug section if debug mode is off

    with st.expander("🔍 Debug KPI Calculations", expanded=False):
        st.markdown("**Debug why you might be getting 100% score**")

        if st.button("🐛 Analyze KPI Data", use_container_width=True):
            debug_assessment_calculation(identifier, hierarchy_level, hierarchy_model)


def debug_assessment_calculation(identifier, hierarchy_level, hierarchy_model):
    """Debug assessment calculation step by step"""
    try:
        # Get the data
        with st.spinner("📊 Loading data for debug analysis..."):
            data = st.session_state.data_service.get_data(identifier, hierarchy_level, hierarchy_model)

        if data.empty:
            st.error("No data found for this identifier")
            return

        # Convert to dict for analysis
        record = data.iloc[0].to_dict()

        st.markdown("---")
        st.subheader("📊 Raw Data Analysis")
        st.info("🗄️ **Debug Data Source:** V_CIRCULARITY_ASSESSMENTS_WITH_RLS (Row-Level Security applied)")

        # Show KPI-related fields only
        from config import KPI_DEFINITIONS

        for kpi_id, kpi_def in KPI_DEFINITIONS.items():
            st.markdown(f"**{kpi_id}: {kpi_def['name']}**")

            if kpi_def['type'] == 'threshold':
                primary_field = kpi_def['database_fields']['primary']
                threshold_field = kpi_def['database_fields'].get('threshold')

                primary_value = record.get(primary_field)
                threshold_value = record.get(threshold_field) if threshold_field else kpi_def['calculation']['default_threshold']

                col1, col2 = st.columns(2)
                with col1:
                    st.write(f"Value: `{primary_value}` ({primary_field})")
                with col2:
                    st.write(f"Threshold: `{threshold_value}` ({threshold_field or 'default'})")

                # Show calculation
                try:
                    val = float(primary_value) if primary_value is not None else 0
                    thresh = float(threshold_value) if threshold_value is not None else 75
                    score = min(100, (val / thresh) * 100) if thresh > 0 else (100 if val > 0 else 0)
                    met = score >= 100
                    st.write(f"**Calculation:** {val} / {thresh} * 100 = {score:.1f}% → {'✅ MET' if met else '❌ NOT MET'}")
                except Exception as e:
                    st.error(f"Calculation error: {e}")

            elif kpi_def['type'] == 'check':
                field = kpi_def['database_fields']['primary']
                value = record.get(field)
                expected = kpi_def['calculation'].get('expected_values', kpi_def['calculation'].get('expected_value'))

                st.write(f"Value: `{value}` ({field})")
                st.write(f"Expected: `{expected}`")

                if isinstance(expected, list):
                    met = value in expected
                    st.write(f"**Check:** `{value}` in {expected} = {met}")
                else:
                    met = value == expected
                    st.write(f"**Check:** `{value}` == `{expected}` = {met}")

                # NEW MAY 2025: Special handling for KPI6 Lifetime - show 8-year enforcement
                if kpi_id == 'KPI6_Lifetime' and met:
                    st.write("")
                    st.info("🆕 **NEW MAY 2025 MANDATORY REQUIREMENT:** Checking 8-year availability...")

                    product_type = record.get('Product_Type', 'Active')
                    st.write(f"**Product Type:** `{product_type}` (Active requires 8yr, Passive has alternative)")

                    if product_type == 'Passive':
                        design_lifetime = record.get('Circular Design Principles Lifetime')
                        st.write(f"**Design for Long Lifetime (KPI1):** `{design_lifetime}`")

                        if design_lifetime in ['Y', 'Yes', True, 'yes', 'y']:
                            st.success("✅ Passive product with 'Design for long lifetime' → 8-year requirement WAIVED")
                            has_8year = True
                        else:
                            st.warning("⚠️ Passive product but no 'Design for long lifetime' → Checking 8-year fields...")
                            durability_2 = record.get('Product_Durability_2')
                            durability_5 = record.get('Product_Durability_5')
                            st.write(f"  - **Product_Durability_2** (Spare parts 8yr): `{durability_2}`")
                            st.write(f"  - **Product_Durability_5** (Software 8yr): `{durability_5}`")
                            has_8year = durability_2 in ['Y', 'Yes', True, 'yes', 'y'] or durability_5 in ['Y', 'Yes', True, 'yes', 'y']
                    else:
                        # Active product - must check 8-year fields
                        durability_2 = record.get('Product_Durability_2')
                        durability_5 = record.get('Product_Durability_5')
                        st.write(f"  - **Product_Durability_2** (Spare parts 8yr): `{durability_2}`")
                        st.write(f"  - **Product_Durability_5** (Software/firmware 8yr): `{durability_5}`")
                        has_8year = durability_2 in ['Y', 'Yes', True, 'yes', 'y'] or durability_5 in ['Y', 'Yes', True, 'yes', 'y']

                    if not has_8year:
                        met = False
                        st.error("❌ **8-YEAR REQUIREMENT FAILED:** At least one 8-year field must be 'Yes'")
                        st.write("**Final Result after 8-year check:** ❌ NOT MET")
                    else:
                        st.success("✅ **8-YEAR REQUIREMENT PASSED**")
                        st.write("**Final Result after 8-year check:** ✅ MET")
                else:
                    st.write(f"**Result:** {'✅ MET' if met else '❌ NOT MET'}")

                # Show potential issue (for non-Lifetime KPIs or when baseline fails)
                if kpi_id != 'KPI6_Lifetime' or not met:
                    if value is None and met:
                        st.error("🚨 **BUG DETECTED**: None/null value incorrectly matches expected value!")
                    elif value == "" and met:
                        st.warning("⚠️ **POTENTIAL ISSUE**: Empty string might be matching unexpectedly")

            elif kpi_def['type'] == 'calculated':
                if kpi_id == 'KPI2_Sourcing':
                    weight = record.get('Product_Total_Weight', 0)
                    materials = kpi_def['database_fields']['materials']

                    st.write(f"Total Weight: `{weight}`")
                    st.write("Sustainable Materials:")

                    total_sustainable = 0
                    for material_field in materials:
                        mat_value = record.get(material_field, 0)
                        st.write(f"  - {material_field}: `{mat_value}`")
                        try:
                            total_sustainable += float(mat_value) if mat_value else 0
                        except (ValueError, TypeError) as e:
                            logger.debug(f"Non-numeric value in material field {material_field}", exception=e, value=mat_value)
                            pass

                    try:
                        weight_val = float(weight) if weight else 0
                        if weight_val > 0:
                            percentage = (total_sustainable / weight_val) * 100
                            threshold = kpi_def['calculation']['threshold']
                            score = min(100, (percentage / threshold) * 100) if threshold > 0 else 0
                            met = percentage >= threshold

                            st.write(f"**Calculation:** {total_sustainable} / {weight_val} * 100 = {percentage:.1f}%")
                            st.write(f"**Score:** {percentage:.1f}% / {threshold}% * 100 = {score:.1f}% → {'✅ MET' if met else '❌ NOT MET'}")
                        else:
                            st.write("**No weight data** → ❌ NOT MET")
                    except Exception as e:
                        st.error(f"Calculation error: {e}")

                elif kpi_id == 'KPI4_PackagingandLogistics':
                    total_weight = record.get('Packaging_Total_Weight', 0)
                    percentage = record.get('Packaging_Sustainable_Percentage', 0)

                    st.write(f"Total Weight: `{total_weight}` kg")
                    st.write(f"Sustainable Percentage: `{percentage}%` (from Excel K58)")

                    try:
                        percentage = float(percentage) if percentage else 0
                        threshold = kpi_def['calculation']['threshold']

                        # Score: if percentage >= threshold, score is 100, otherwise proportional
                        if percentage >= threshold:
                            score = 100
                        else:
                            score = (percentage / threshold) * 100 if threshold > 0 else 0

                        met = percentage >= threshold

                        st.write(f"**Final Percentage:** {percentage:.1f}%")
                        st.write(f"**Score:** {score:.1f}% → {'✅ MET' if met else '❌ NOT MET'} (threshold: {threshold}%)")
                    except Exception as e:
                        st.error(f"Calculation error: {e}")

            st.markdown("---")

        # Run actual assessment comparison
        st.subheader("🎯 Assessment Results Comparison")
        with st.spinner("🎯 Running assessment calculation..."):
            from SERVICES.assessment_service import AssessmentService
            assessment_service = AssessmentService()
            results = assessment_service.calculate_assessment(data, hierarchy_level)

        st.write(f"**Overall Score:** {results['score']:.1f}%")
        st.write(f"**KPIs Fulfilled:** {results['kpis_fulfilled']}/{results['total_kpis']}")

        # Show category breakdown
        for category, details in results.get('category_results', {}).items():
            status = "✅" if details['met'] else "❌"
            st.write(f"{status} **{category}**: {details['score']:.1f}% - {details['status']}")

    except Exception as e:
        st.error(f"Error analyzing data: {str(e)}")
        st.write("Make sure you have uploaded assessment data and selected an identifier.")
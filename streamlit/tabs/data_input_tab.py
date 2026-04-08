"""
Data Input Tab Module
Handles manual data entry and Excel upload functionality
"""

import streamlit as st
import pandas as pd
from datetime import datetime
from io import BytesIO
import json

from SERVICES.logging_service import logger
from SERVICES.session_lock import SessionStateLock

from config import (
    FIELD_MAPPING, RECYCLING_RATES, PART_TYPES, TRANSPORT_MODES,
    PACKAGING_MATERIALS, SUSTAINABLE_PACKAGING_TYPES,
    CERTIFICATION_SCHEMES, EFFICIENCY_CRITERIA, LIFETIME_CRITERIA,
    LIFETIME_EXTENSION_SERVICES, TAKEBACK_SERVICES, CRITICAL_RAW_MATERIALS,
    EOL_INSTRUCTIONS_REQUIREMENTS, is_fully_sustainable, SYSTEM_ADMINS,
    get_system_admins_from_db
)

from TABS.data_input_subtabs import (
    render_essential_tab,
    render_design_tab,
    render_sourcing_tab,
    render_waste_landfill_tab,
    render_packaging_tab,
    render_efficiency_tab,
    render_lifetime_tab,
    render_takeback_tab,
    render_recycling_tab,
    render_ecosolutions_tab
)
from COMPONENTS.session_timeout_warning import (
    render_timeout_warning,
    update_activity,
    initialize_session_activity
)
from SERVICES.logging_service import logger
from SERVICES.session_lock import SessionStateLock
from SERVICES.input_validation import InputValidator


def render_data_input_tab():
    """Main data input tab renderer"""
    st.header("📥 Data Input")

    # Introductory information
    st.markdown("""
    **How to input circularity data:**

    ✏️ **Manually input data** via the interface below.

    📤 **Upload an existing Circularity Assessment Excel template** found on wiki (has to be version 13/V13): [ABB's circularity approach | KPI guidelines - ABB Wiki](https://wiki.abb.com/pages/viewpage.action?pageId=685524113)

    ---

    **To view assessments:**
    1. Go to the **Assessment** tab at the top
    2. Select the hierarchy model and level in the sidebar (left panel)
    3. Enter or select the identifier you want to assess
    4. Click **"Show Assessment"** to view KPI scores and analysis
    """)

    st.markdown("---")

    # Show persistent navigation messages if flags are set
    if st.session_state.get('show_validation_message', False):
        st.success("✅ **Changes Submitted!** Please check the **🔍 Validation** tab at the top to view submitted changes.")
        st.info("💡 All submitted data changes require validation approval.")
        st.session_state.show_validation_message = False  # Clear after showing

    # Get hierarchy model (new addition)
    hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')

    # Get selections from session state based on hierarchy model
    if hierarchy_model == "Offering Tree (CID)":
        hierarchy_level = st.session_state.get('current_cid_hierarchy', 'CID Level 8')
        identifiers_list = st.session_state.get('cid_identifiers_list', [])
        identifier_name = "CID(s)"
        assessment_mode = st.session_state.get('cid_assessment_mode', 'Single Item')
    else:
        hierarchy_level = st.session_state.get('current_hierarchy', 'GP ID')
        identifiers_list = st.session_state.get('identifiers_list', [])
        identifier_name = "GPID(s)"
        assessment_mode = st.session_state.get('assessment_mode', 'Single Item')

    # Show current hierarchy settings if configured
    if identifiers_list:
        st.info(f"📊 **Using:** {hierarchy_model} | **Level:** {hierarchy_level} | **Mode:** {assessment_mode} | **Identifier(s):** {', '.join(identifiers_list[:3])}{'...' if len(identifiers_list) > 3 else ''}")

    # Input method selection with larger heading
    st.markdown("### Choose Input Method")
    input_method = st.radio(
        "Select how you want to input data:",
        ["✏️ Manual Entry", "📤 Upload Excel", "📋 View Current Data"],
        horizontal=True,
        index=0,
        label_visibility="collapsed"
    )

    # Explanation of input methods
    if input_method == "📋 View Current Data":
        st.info("ℹ️ **View Current Data** shows the saved and validated data from the database. This is the official data that has been saved and validated through the 4-eye principle.")

    if input_method == "📤 Upload Excel":
        # For Excel upload, hierarchy info is auto-detected from file - sidebar settings are ignored
        render_excel_upload()

    elif input_method == "✏️ Manual Entry":
        if not identifiers_list:
            st.warning(f"⚠️ Please select a hierarchy model and assessment level in the sidebar, then choose or enter your {identifier_name}")
            return
        # Pass hierarchy model to manual entry
        render_manual_entry(identifiers_list, hierarchy_level, assessment_mode, hierarchy_model)

    else:  # View Current Data

        if not identifiers_list:
            st.warning(f"⚠️ Please select a hierarchy model and assessment level in the sidebar, then choose your {identifier_name}")
            return
        if assessment_mode == "Single Item" and identifiers_list:
            # Pass hierarchy model to data view
            render_current_data_view(identifiers_list[0], hierarchy_level, hierarchy_model)
        else:
            st.info("Select a single item to view its current data")


def render_excel_upload():
    """Render Excel upload section - sidebar settings are ignored"""
    st.markdown("### 📤 Upload Completed Excel Assessment")

    # Admin-only information about Excel upload functionality
    from config import SYSTEM_ADMINS
    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    if is_admin:
        st.info("🔧 **[ADMIN ONLY]** 📋 **Expected Files**: Upload completed Excel assessment templates (V13) containing calculated KPIs and evaluation results.")
        st.info("🔧 **[ADMIN ONLY]** 🤖 **Auto-Detection**: Hierarchy model, level, and identifiers are automatically extracted from your files.")
        st.info("🔧 **[ADMIN ONLY]** ⚙️ **Note**: Sidebar hierarchy settings are ignored - Excel files determine their own hierarchy.")
        st.info("🔧 **[ADMIN ONLY]** 📊 **Multiple Files**: You can upload several Excel files at once for batch processing.")
        st.warning("🔧 **[ADMIN ONLY]** 🔐 **4-Eye Principle**: All Excel uploads require validation approval before being saved to the database.")

    # Add a unique key to the file uploader
    uploaded_files = st.file_uploader(
        "Choose Excel files",
        type=['xlsx', 'xls', 'xlsm'],
        help="Upload Excel assessment templates (multiple files supported)",
        accept_multiple_files=True,
        key="excel_uploader"  # This key allows us to clear it programmatically
    )

    if uploaded_files is not None and len(uploaded_files) > 0:
        # Create a unique identifier for this set of files to prevent re-processing
        file_ids = tuple(sorted([f.name + str(f.size) for f in uploaded_files]))

        # DEBUG: Show what's happening (admin debug mode only)
        if is_admin and st.session_state.get('debug_mode', False):
            st.info(f"🔍 DEBUG: File uploader triggered")
            st.write(f"Current file IDs: {file_ids}")
            st.write(f"Last processed IDs: {st.session_state.get('last_processed_files')}")
            st.write(f"Will process: {st.session_state.get('last_processed_files') != file_ids}")

        # Only process if this is a new set of files
        if st.session_state.get('last_processed_files') != file_ids:
            if is_admin and st.session_state.get('debug_mode', False):
                st.success("✅ Processing files (new or different from last)")
            # Process files and check if any completed successfully
            if is_admin:
                st.write(f"🔧 [DEBUG] Calling process_multiple_excel_uploads()")
            any_files_completed = process_multiple_excel_uploads(uploaded_files)
            if is_admin:
                st.write(f"🔧 [DEBUG] process_multiple_excel_uploads() returned: {any_files_completed}")
            # Only mark as processed if at least one file completed successfully
            # This prevents marking files as "processed" when they're just waiting for user confirmation
            if any_files_completed:
                st.session_state.last_processed_files = file_ids
                if is_admin:
                    st.write(f"🔧 [DEBUG] ✅ Marked files as processed (last_processed_files = {file_ids})")
            else:
                if is_admin:
                    st.write(f"🔧 [DEBUG] ⚠️ NOT marking files as processed (waiting for confirmation or failed)")
        else:
            # File already processed - offer to reset and try again
            st.warning("⏭️ **File already processed**")
            st.info("""
            This file was already uploaded in this session.

            **Options:**
            1. Use the button below to reset and re-upload
            2. Rename the file (e.g., add "_v2") and upload again
            3. Refresh the page to clear all session data
            """)

            col1, col2 = st.columns([1, 3])
            with col1:
                if st.button("🔄 Reset & Try Again", type="primary"):
                    # Clear the file tracking
                    st.session_state.last_processed_files = None
                    st.session_state.last_processed_file = None
                    st.session_state.file_save_complete = False
                    # Clear batch processing tracking
                    if 'batch_processed_files' in st.session_state:
                        st.session_state.batch_processed_files.clear()
                    # Clear batch key to allow reprocessing
                    if 'current_batch_key' in st.session_state:
                        del st.session_state.current_batch_key
                    # Clear extraction caches (both internal excel_service cache and data_input_tab cache)
                    keys_to_remove = [k for k in st.session_state.keys()
                                     if k.startswith('excel_extraction_') or k.startswith('extracted_') or k.startswith('unverified_confirmed_')]
                    for key in keys_to_remove:
                        del st.session_state[key]
                    st.success("✅ Session reset - you can now upload the file again")
                    st.rerun()


def clean_kpi_data_for_save(kpi_data):
    """
    Clean and validate KPI data before saving to database

    Performs type conversion and data cleaning to prevent database save errors:
    - Converts numeric fields from strings to floats
    - Removes empty/null placeholder values
    - Strips whitespace from text fields
    - Handles mixed data types gracefully

    Args:
        kpi_data: Dictionary of KPI field names to values

    Returns:
        Dictionary with cleaned and properly typed values
    """
    import re

    cleaned_data = {}

    # Known numeric fields that might have text values
    # These need to be converted from string to float/int
    numeric_fields = {
        # Weight fields
        'Existing_Product_Weight',
        'Redesigned_Product_Weight',
        'Product_Total_Weight',
        'Packaging_Total_Weight',

        # Sustainable material fields
        'Product_Sustainable_Material_Mechanical_Recycled',
        'Product_Sustainable_Material_Chemical_Recycled',
        'Product_Sustainable_Material_Biobased',
        'Product_Sustainable_Material_PostIndustrial',
        'Product_Sustainable_Material_CertifiedLowEmission',
        'Product_Sustainable_Material_PostConsumer',

        # Rate and threshold fields
        'Circular Design Principles Recyclability Rate',
        'Circular Design Principles Recyclability Rate Threshold',
        'Circular Design Principles Resource Reduction Threshold',
        'Sustainable Material Content Threshold',
        'Sustainable Material Content in Packaging Threshold',

        # Percentage fields
        'Waste_To_Landfill_Percentage',
        'Packaging_Sustainable_Percentage',

        # Years fields
        'Product_Expected_Lifetime_Years',
        'Lifetime_Extension_Years'
    }

    for key, value in kpi_data.items():
        if key in numeric_fields:
            # Try to extract numeric value from text
            if isinstance(value, str):
                # Look for numbers in the text
                numbers = re.findall(r'\d+\.?\d*', value)
                if numbers:
                    try:
                        cleaned_data[key] = float(numbers[0])
                    except (ValueError, TypeError) as e:
                        logger.warning(f"Failed to convert numeric field {key} from string", exception=e, value=value)
                        cleaned_data[key] = None  # Set to NULL if can't convert
                else:
                    cleaned_data[key] = None  # Set to NULL if no numbers found
            elif isinstance(value, (int, float)):
                cleaned_data[key] = value
            else:
                cleaned_data[key] = None
        else:
            # Non-numeric fields - keep as is but clean up
            if isinstance(value, str):
                # Clean up text values
                cleaned_value = value.strip()
                if cleaned_value in ['', 'Not Set', 'N/A', 'NULL']:
                    cleaned_data[key] = None
                else:
                    cleaned_data[key] = cleaned_value
            else:
                cleaned_data[key] = value

    return cleaned_data


def process_multiple_excel_uploads(uploaded_files):
    """Process multiple uploaded Excel files - auto-detects hierarchy from files

    Returns:
        bool: True if at least one file was successfully processed, False otherwise
    """

    if not uploaded_files:
        return False

    # Use session lock to prevent concurrent batch uploads
    try:
        username = st.session_state.get('username', 'Unknown User')

        # DEBUG: Check lock status
        from config import is_current_user_admin
        is_admin = is_current_user_admin()

        if is_admin and st.session_state.get('debug_mode', False):
            is_locked = SessionStateLock.is_locked('batch_upload_processing')
            current_owner = SessionStateLock.get_lock_owner('batch_upload_processing')
            st.info(f"🔒 DEBUG: Lock status before acquire")
            st.write(f"Is locked: {is_locked}")
            st.write(f"Current owner: {current_owner}")
            st.write(f"Trying to acquire as: {username} (Excel Upload)")

        # If lock is held by the same user, force release it (stuck from previous upload)
        current_owner = SessionStateLock.get_lock_owner('batch_upload_processing')
        if current_owner and username in current_owner:
            if is_admin and st.session_state.get('debug_mode', False):
                st.warning(f"🔓 DEBUG: Releasing stuck lock held by same user ({current_owner})")
            SessionStateLock.force_release('batch_upload_processing')
            logger.info(f"Released stuck lock for {username} - was held by {current_owner}")

        with SessionStateLock.acquire('batch_upload_processing', owner=f'{username} (Excel Upload)', timeout=10.0):
            if is_admin and st.session_state.get('debug_mode', False):
                st.success("✅ Lock acquired successfully")

            st.markdown(f"### 📊 Processing {len(uploaded_files)} Excel file(s)")

            # Initialize session state for batch processing
            if 'batch_processing_results' not in st.session_state:
                st.session_state.batch_processing_results = {}

            # Process files and return True if any were successfully processed
            return _process_uploads_locked(uploaded_files)

    except TimeoutError:
        # Get information about the active upload
        lock_owner = SessionStateLock.get_lock_owner('batch_upload_processing')

        if lock_owner:
            st.error(f"❌ Another upload is currently in progress by: **{lock_owner}**")
            st.info("💡 Please wait for the current upload to complete, or contact the user if it appears stuck.")
        else:
            st.error("❌ Another upload is currently in progress. Please wait for it to complete.")

        logger.warning(f"Batch upload blocked - another upload in progress (owner: {lock_owner})")
        return False  # No files processed due to lock timeout


def _process_uploads_locked(uploaded_files):
    """Internal function to process uploads with lock held - auto-detects hierarchy"""

    # PERFORMANCE FIX: Only clear batch processing tracking when starting a NEW batch
    # Create a unique key for this batch of files
    current_batch_key = "_".join([f"{f.name}_{f.size}" for f in uploaded_files])
    previous_batch_key = st.session_state.get('current_batch_key', None)

    if current_batch_key != previous_batch_key:
        # This is a NEW batch - clear previous tracking
        if 'batch_processed_files' in st.session_state:
            st.session_state.batch_processed_files.clear()
            logger.info(f"Cleared batch processing tracking for new batch (key changed)")
        # Clear unverified confirmation from previous batch
        keys_to_remove = [k for k in st.session_state.keys() if k.startswith('unverified_confirmed_')]
        for key in keys_to_remove:
            del st.session_state[key]
        # Clear hierarchy rerun flag from previous batch
        if previous_batch_key:
            old_hierarchy_rerun_key = f"hierarchy_rerun_done_{previous_batch_key}"
            if old_hierarchy_rerun_key in st.session_state:
                del st.session_state[old_hierarchy_rerun_key]
        st.session_state.current_batch_key = current_batch_key
    else:
        # Same batch - keep tracking to prevent O(n²) reprocessing
        logger.info(f"Continuing same batch (key matches) - preserving processed files tracking")

    # Create progress tracking
    progress_bar = st.progress(0)
    status_text = st.empty()

    successful_files = []
    failed_files = []
    all_processed_identifiers = []
    batch_hierarchy_model = None
    batch_hierarchy_level = None

    # Process each file
    for i, uploaded_file in enumerate(uploaded_files):
        filename = uploaded_file.name
        progress = (i + 1) / len(uploaded_files)
        progress_bar.progress(progress)
        status_text.text(f"Processing file {i + 1}/{len(uploaded_files)}: {filename}")

        # Create a container for this file's results
        with st.expander(f"📄 {filename}", expanded=True):
            try:
                # Check if extraction is cached to show accurate spinner message
                file_cache_key = f"extracted_{uploaded_file.name}_{uploaded_file.size}"
                is_cached = file_cache_key in st.session_state

                # Process individual file and collect identifiers (auto-detects hierarchy)
                spinner_msg = f"Processing {filename}... (using cached data)" if is_cached else f"Processing {filename}... (extracting data, validating, creating changelog)"
                with st.spinner(spinner_msg):
                    file_identifiers, hierarchy_model, hierarchy_level_detected = process_single_file_in_batch(
                        uploaded_file
                    )

                # Check if processing was incomplete (waiting for user confirmation)
                if file_identifiers is None:
                    # User needs to confirm something (division, checkbox, etc.)
                    # UI is showing in the expander, just skip this file for now
                    username_here = st.session_state.get('username', '').lower()
                    if 'data_service' in st.session_state:
                        admins_here = get_system_admins_from_db(st.session_state.data_service.session)
                    else:
                        from config import SYSTEM_ADMINS
                        admins_here = [admin.lower() for admin in SYSTEM_ADMINS]
                    is_admin_here = username_here in admins_here
                    if is_admin_here:
                        st.write(f"🔧 [DEBUG] Skipping file (returned None) - waiting for user confirmation")
                    continue

                successful_files.append(filename)
                st.success(f"✅ {filename} processed successfully")

                # Collect identifiers for assessment
                all_processed_identifiers.extend(file_identifiers)

                # Set batch hierarchy info (use the first successful file's hierarchy)
                if batch_hierarchy_model is None:
                    batch_hierarchy_model = hierarchy_model
                    batch_hierarchy_level = hierarchy_level_detected

            except TypeError as e:
                # Type errors need detailed debugging - show full context
                import traceback
                error_details = traceback.format_exc()
                failed_files.append((filename, str(e)))
                st.error(f"❌ Failed to process {filename}: {str(e)}")

                # Show detailed traceback for admins
                try:
                    from config import is_current_user_admin
                    is_admin_error = is_current_user_admin()
                except:
                    is_admin_error = False

                if is_admin_error:
                    with st.expander("🔧 [ADMIN ONLY] Full Error Traceback", expanded=True):
                        st.code(error_details, language="python")
                        st.write("**Error type:** TypeError (comparing incompatible types like str vs float)")
                        st.write("**Common causes:**")
                        st.write("- Numeric field contains text value")
                        st.write("- Empty cell read as empty string instead of None")
                        st.write("- Field validation expecting number but got string")
                        st.write("**Look for the last line before 'TypeError' to see which field/comparison failed**")
            except Exception as e:
                failed_files.append((filename, str(e)))
                st.error(f"❌ Failed to process {filename}: {str(e)}")

    # Final summary with discrete completion feedback
    progress_bar.progress(1.0)
    status_text.text("✅ Batch processing complete!")

    # Discrete success indication - brief pause to show completion
    import time
    time.sleep(0.5)  # Brief pause to let users see the completion
    status_text.empty()  # Clear the status text after showing completion

    # Display concise batch processing results
    from config import SYSTEM_ADMINS
    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    if successful_files:
        st.success(f"✅ **{len(successful_files)} file(s) processed successfully**")

    if failed_files:
        st.error(f"❌ **{len(failed_files)} file(s) failed**")
        for file, error in failed_files:
            st.error(f"• {file}: {error}")

    # Show admin details in expander
    if is_admin and (successful_files or all_processed_identifiers):
        with st.expander("🔧 [ADMIN ONLY] 🔍 Debug: Batch Processing Details", expanded=False):
            if successful_files:
                st.write("**Successful files:**")
                for file in successful_files:
                    st.write(f"- {file}")

            if all_processed_identifiers:
                unique_identifiers = list(set(all_processed_identifiers))
                st.info(f"📊 Total unique identifiers: {len(unique_identifiers)}")
                if len(unique_identifiers) <= 10:
                    st.write("**Identifiers:**", ", ".join(unique_identifiers))
                else:
                    st.write("**Sample identifiers:**", ", ".join(unique_identifiers[:10]) + f" ... and {len(unique_identifiers)-10} more")

    # Show next steps information (no buttons to avoid tab switching issues)
    if successful_files:
        if all_processed_identifiers:
            unique_identifiers = list(set(all_processed_identifiers))

            # Store processed identifiers for assessment tab (without button click)
            if batch_hierarchy_model == "Offering Tree (CID)":
                st.session_state.current_cid_hierarchy = batch_hierarchy_level
                # Set both cid_identifiers_list (for sidebar) and cid_list (for assessment tab)
                st.session_state.cid_identifiers_list = unique_identifiers
                st.session_state.cid_list = unique_identifiers  # Assessment tab compatibility
                st.session_state.current_cid = unique_identifiers[0] if unique_identifiers else ""
                st.session_state.current_cid_identifier = unique_identifiers[0] if unique_identifiers else ""
                # Enable manual CID entry since Excel upload CIDs might not be in dropdown
                st.session_state.cid_from_excel_upload = True
                # Note: cid_assessment_mode is controlled by sidebar widget - don't set directly
            else:
                st.session_state.current_hierarchy = batch_hierarchy_level
                st.session_state.identifiers_list = unique_identifiers
                st.session_state.current_identifier = unique_identifiers[0] if unique_identifiers else ""
                # Note: assessment_mode is controlled by sidebar widget - don't set directly

            # Set the hierarchy model
            old_hierarchy = st.session_state.get('hierarchy_model')
            st.session_state.hierarchy_model = batch_hierarchy_model

            # Check if hierarchy model changed (mismatch detected during upload)
            hierarchy_changed = old_hierarchy and old_hierarchy != batch_hierarchy_model

            # Debug output for hierarchy change detection
            if is_admin:
                st.write(f"🔧 [DEBUG] Hierarchy check: old=`{old_hierarchy}`, new=`{batch_hierarchy_model}`, changed=`{hierarchy_changed}`")

            # Concise next steps with clear selection instructions
            st.success(f"""
            ✅ **Upload complete!** Processed {len(unique_identifiers)} identifier(s) at **{batch_hierarchy_level}** level.
            """)

            # If hierarchy changed, show message and trigger rerun to update sidebar
            # Use a flag to prevent infinite rerun loop - only trigger once per batch
            batch_key_for_rerun = st.session_state.get('current_batch_key', 'default')
            hierarchy_rerun_key = f"hierarchy_rerun_done_{batch_key_for_rerun}"
            already_triggered_rerun = st.session_state.get(hierarchy_rerun_key, False)

            if hierarchy_changed and not already_triggered_rerun:
                st.info(f"""
                📌 **Hierarchy Model Updated:** Switched from `{old_hierarchy}` to `{batch_hierarchy_model}` based on Excel content.

                Updating sidebar selection...
                """)
                # Mark that we've triggered this rerun to prevent infinite loop
                st.session_state[hierarchy_rerun_key] = True
                # Use setTimeout equivalent by showing message then triggering rerun
                import time
                time.sleep(1)  # Brief pause to show message
                st.rerun()

            # Show different guidance based on single vs multiple items
            if len(unique_identifiers) == 1:
                st.info(f"""
                **📋 What Happened:**

                ✅ Changes saved to change log
                ✅ KPI assessment completed automatically
                ✅ Submitted for validation with comment: "Excel upload: {uploaded_file.name if 'uploaded_file' in locals() else 'file'}"

                **Next Steps:**

                🎯 **You're all done!** A validator will review and approve your changes.

                **Uploaded item:** `{unique_identifiers[0]}`
                """)
            else:
                st.info(f"""
                **📋 What Happened:**

                ✅ Changes saved to change log for {len(unique_identifiers)} items
                ✅ KPI assessments completed automatically
                ✅ Submitted for validation with comment: "Excel upload: {uploaded_file.name if 'uploaded_file' in locals() else 'file'}"

                **Next Steps:**

                🎯 **You're all done!** A validator will review and approve your changes (batch approval available).

                **Uploaded items:** {', '.join(unique_identifiers[:5])}{'...' if len(unique_identifiers) > 5 else ''}
                """)
            # Admin debug
            if is_admin:
                st.write(f"🔧 [DEBUG] _process_uploads_locked() returning True (success with identifiers)")
            return True  # Files successfully processed and identifiers collected

        else:
            # Debug case: files processed but no identifiers collected
            st.warning("⚠️ Files were processed successfully but no identifiers were collected for assessment.")
            st.info("""
            **This might indicate:**
            - Excel files don't contain extractable KPI data
            - Permission restrictions (Row-Level Security)
            - File format issues

            **Recommended actions:**
            - Try uploading files individually to isolate the issue
            - Check the **📊 Reports** tab for staged file status
            - Ensure files use the V13 Excel template format
            """)
            # Admin debug
            if is_admin:
                st.write(f"🔧 [DEBUG] _process_uploads_locked() returning False (files processed but no identifiers)")
        return False  # No files completed successfully
    else:
        # Only show error if there were actual failures (not just waiting for user input)
        if failed_files:
            st.error("❌ No files were processed successfully. Please check the errors above and try again.")
        else:
            # Files are waiting for user confirmation (division selection, proceed button, etc.)
            # This is not an error state - the UI is showing and waiting for user action
            if is_admin:
                st.write(f"🔧 [DEBUG] No successful_files yet - waiting for user confirmation (not showing error)")
        # Admin debug
        if is_admin:
            st.write(f"🔧 [DEBUG] _process_uploads_locked() returning False (no successful files)")
        return False  # No files completed successfully


def process_single_file_in_batch(uploaded_file):
    """Process a single file within a batch upload - auto-detects hierarchy from Excel
    Returns: (identifiers_list, hierarchy_model, hierarchy_level)
    """
    from config import SYSTEM_ADMINS
    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    # Initialize batch processing tracking if not exists
    if 'batch_processed_files' not in st.session_state:
        st.session_state.batch_processed_files = set()

    # Create unique file key for tracking processing completion
    file_processing_key = f"processed_{uploaded_file.name}_{uploaded_file.size}"

    # PERFORMANCE FIX: Skip files that have already been fully processed
    # This prevents O(n²) behavior when st.rerun() is called during batch uploads
    if file_processing_key in st.session_state.batch_processed_files:
        logger.info(f"Skipping already processed file: {uploaded_file.name}")
        # Admin debug
        if is_admin:
            st.write(f"🔧 [DEBUG] File marked as already processed: `{file_processing_key}`")
        # Return cached results from the completed processing
        if f"result_{file_processing_key}" in st.session_state:
            cached_result = st.session_state[f"result_{file_processing_key}"]
            st.success(f"✅ **{uploaded_file.name}** (already processed, skipping)")
            if is_admin:
                st.write(f"🔧 [DEBUG] Returning cached result: {cached_result}")
            return cached_result
        else:
            # File marked as processed but no results cached - process normally
            logger.warning(f"File marked as processed but no cached results found: {uploaded_file.name}")
            if is_admin:
                st.write(f"🔧 [DEBUG] ⚠️ File marked as processed but no cached result found - removing from set")
            # Remove from processed set to allow reprocessing
            st.session_state.batch_processed_files.discard(file_processing_key)

    # Cache extraction results to avoid reprocessing on reruns (e.g., when checkbox is clicked)
    file_cache_key = f"extracted_{uploaded_file.name}_{uploaded_file.size}"

    # Admin debug: Show extraction cache status
    if is_admin:
        st.write(f"🔧 [DEBUG] Extraction cache key: `{file_cache_key}`")
        st.write(f"🔧 [DEBUG] Extraction cache exists: {file_cache_key in st.session_state}")

    if file_cache_key in st.session_state:
        # Reuse cached extraction results from previous run
        result = st.session_state[file_cache_key]
        logger.debug(f"Reusing cached extraction for {uploaded_file.name}")
        if is_admin:
            st.write(f"🔧 [DEBUG] Using cached extraction result")
    else:
        # Extract data from Excel using the existing service (auto-detects hierarchy)
        if is_admin:
            st.write(f"🔧 [DEBUG] Calling extract_from_excel() for fresh extraction")
        result = st.session_state.excel_service.extract_from_excel(uploaded_file)
        # Only cache non-empty results (empty means user hasn't confirmed unverified identifiers yet)
        if result:
            st.session_state[file_cache_key] = result
            logger.debug(f"Cached extraction results for {uploaded_file.name}")
            if is_admin:
                st.write(f"🔧 [DEBUG] ✅ Cached successful extraction result")
        else:
            logger.debug(f"Empty result from extraction (likely waiting for user confirmation) - not caching")
            if is_admin:
                st.write(f"🔧 [DEBUG] ⚠️ Empty result from extraction - NOT caching (waiting for user confirmation)")

    # Admin debug: Show extraction result
    if is_admin:
        st.write(f"🔧 [DEBUG] Extraction result: {'Empty {}' if not result else 'Has data'}")
        if result:
            st.write(f"  - Hierarchy: {result.get('hierarchy_model')}")
            st.write(f"  - Level: {result.get('hierarchy_level')}")
            st.write(f"  - Identifiers count: {len(result.get('identifiers', []))}")

    if not result:
        # Empty result means waiting for user to confirm (division selection, checkbox, etc.)
        # This is not an error - the UI is showing and waiting for user action
        # Just return without processing further
        if is_admin:
            st.write(f"🔧 [DEBUG] Returning (None, None, None) - waiting for user confirmation")
        return None, None, None

    # Extract information from the result
    detected_hierarchy = result.get('hierarchy_model')
    detected_level = result.get('hierarchy_level')
    identifiers_from_excel = result.get('identifiers', [])
    kpi_data = result.get('kpi_data', {})

    # Get CID tree level map for PL code expansion (each CID has its own level)
    cid_tree_level_map = result.get('cid_tree_level_map', {})
    is_mixed_cid_levels = (detected_level == 'MIXED_CID_LEVELS')

    if not detected_hierarchy or not detected_level:
        raise Exception("Could not detect hierarchy model or level from Excel file")

    # Check if user has already confirmed upload - if so, skip all the detail display
    # and jump straight to the submission process to avoid repetitive messages
    auto_collapse = st.session_state.get('hide_upload_details', False)

    if not auto_collapse:
        # Only show extraction details if user hasn't confirmed yet
        if is_admin:
            with st.expander("🔧 [ADMIN ONLY] 🔍 Debug: Extraction Details", expanded=True):
                st.info(f"📋 Detected: **{detected_hierarchy}** | Level: **{detected_level}**")
                if identifiers_from_excel:
                    st.success(f"✅ Detected identifier(s): {', '.join(identifiers_from_excel)}")
                if kpi_data:
                    st.success(f"✅ Extracted KPI data with {len(kpi_data)} field(s)")

    # Use identifiers from Excel service result
    identifiers = identifiers_from_excel if identifiers_from_excel else []

    # Show user-facing message about identified items (not admin-only)
    if not auto_collapse:
        if identifiers:
            item_count = len(identifiers)
            item_word = "item" if item_count == 1 else "items"
            st.info(f"📋 **{item_count} {item_word} identified** in {uploaded_file.name}")

            # Show list of identifiers in an expandable section
            with st.expander(f"View identified {item_word}", expanded=False):
                st.markdown(f"**Hierarchy:** {detected_hierarchy}")
                st.markdown(f"**Level:** {detected_level}")
                st.markdown(f"**Identifiers:**")
                for idx, identifier in enumerate(identifiers, 1):
                    st.markdown(f"  {idx}. `{identifier}`")
        else:
            st.warning("⚠️ No identifiers found in Excel file")

    # VALIDATE IDENTIFIERS AGAINST MASTER DATA
    # This checks if identifiers exist in product catalog (V_GPID_DIMENSION / V_CID_DIMENSION)
    # NOT to be confused with checking if they have existing assessments (done later)
    verified_identifiers = []
    unverified_identifiers = []

    # Check if validation was already done by excel_service (to avoid redundant validation)
    validation_already_shown = False  # Track if validation UI was already shown
    if 'validation' in result and result['validation']:
        # Use validation result from excel_service (already validated with user confirmation)
        validation_result = result['validation']
        verified_identifiers = validation_result.get('verified', [])
        unverified_identifiers = validation_result.get('unverified', [])
        validation_already_shown = True  # Validation UI was shown in excel_service

        # CRITICAL: Store division and unverified IDs in session state for skeleton creation
        # This must happen here because when auto_collapse=True, the code jumps to line 878
        # and skips the division handling section (lines 798-817)
        if 'excel_upload_division' in result and result['excel_upload_division']:
            st.session_state[f"excel_division_{uploaded_file.name}_{uploaded_file.size}"] = result['excel_upload_division']
            st.session_state[f"excel_unverified_{uploaded_file.name}_{uploaded_file.size}"] = unverified_identifiers
            if is_admin:
                st.write(f"🔧 [DEBUG] Stored session state keys for skeleton creation:")
                st.write(f"  - excel_division: `{result['excel_upload_division']}`")
                st.write(f"  - unverified_identifiers: {unverified_identifiers}")

        if is_admin:
            st.write(f"🔧 [DEBUG] Using validation from excel_service result (validation UI already shown)")
            st.write(f"  - Verified: {len(verified_identifiers)}")
            st.write(f"  - Unverified: {len(unverified_identifiers)}")
    elif identifiers and not auto_collapse:
        # Validation not in result - validate now (legacy path)
        spinner_text = "🔍 Validating identifiers against master data..."
        with st.spinner(spinner_text):
            validation_result = st.session_state.data_service.validate_identifiers_flexible(
                identifiers,
                detected_hierarchy,
                detected_level
            )

            verified_identifiers = validation_result['verified']
            unverified_identifiers = validation_result['unverified']

        # Show validation results (only if not already shown in excel_service)
        if not validation_already_shown:
            st.markdown("---")
            st.markdown("### Master Data Validation")

            if verified_identifiers and unverified_identifiers:
                # Mixed case: some verified, some not
                col1, col2 = st.columns(2)
                with col1:
                    st.success(f"✅ **{len(verified_identifiers)} verified** in master data")
                with col2:
                    st.warning(f"⚠️ **{len(unverified_identifiers)} not found** in master data")

                st.info("""
                **Mixed identifiers detected:**
                - Verified identifiers will use master data metadata (division, BA, PG)
                - Unverified identifiers require manual division assignment for RLS filtering
                """)

                with st.expander(f"View {len(unverified_identifiers)} unverified identifier(s)", expanded=True):
                    st.warning("""
                    **These identifiers are NOT found in the product catalog:**
                    - May be typos or data entry errors
                    - May be new products not yet in master data
                    - Will require division assignment to be visible in validation tab
                    """)
                    for idx, unverified_id in enumerate(unverified_identifiers, 1):
                        st.markdown(f"  {idx}. `{unverified_id}`")

            elif unverified_identifiers:
                # All unverified
                st.error(f"❌ **All {len(unverified_identifiers)} identifiers NOT found in master data**")

                st.warning("""
                **None of these identifiers exist in the product catalog:**
                - This usually indicates data entry errors or typos
                - Or these are new products not yet in master data
                - Division assignment is required for RLS filtering
                """)

                with st.expander(f"View {len(unverified_identifiers)} unverified identifier(s)", expanded=True):
                    for idx, unverified_id in enumerate(unverified_identifiers, 1):
                        st.markdown(f"  {idx}. `{unverified_id}`")

            else:
                # All verified
                st.success(f"✅ **All {len(verified_identifiers)} identifiers verified in master data**")
                st.info("All identifiers will use division metadata from product catalog")

        # Request division selection for unverified identifiers
        selected_division_for_unverified = None

        # Admin debug: Show what's in result dict
        if is_admin:
            st.write(f"🔧 [DEBUG] Result dict keys: {list(result.keys())}")
            st.write(f"🔧 [DEBUG] excel_upload_division in result: {'excel_upload_division' in result}")
            if 'excel_upload_division' in result:
                st.write(f"🔧 [DEBUG] excel_upload_division value: `{result['excel_upload_division']}`")
            st.write(f"🔧 [DEBUG] unverified_identifiers list: {unverified_identifiers}")

        # Check if division was already selected by user in excel_service (to avoid redundant UI)
        if 'excel_upload_division' in result and result['excel_upload_division']:
            # Division already selected in excel_service form - use it
            selected_division_for_unverified = result['excel_upload_division']
            if is_admin:
                st.write(f"🔧 [DEBUG] Using division from excel_service result: {selected_division_for_unverified}")
            # Store in session state for later use
            st.session_state[f"excel_division_{uploaded_file.name}_{uploaded_file.size}"] = selected_division_for_unverified
            st.session_state[f"excel_unverified_{uploaded_file.name}_{uploaded_file.size}"] = unverified_identifiers
        elif unverified_identifiers:
            # Division not in result - show division assignment UI (legacy path)
            st.markdown("---")
            st.markdown("### Division Assignment Required")

            st.info("""
            **Why division is needed for unverified identifiers:**
            - Enables Row-Level Security (RLS) filtering
            - Ensures you can see these assessments in the validation tab
            - Tracks which division owns these products
            - Allows proper approval workflow
            """)

            # Get user's divisions for dropdown
            user_divisions = st.session_state.get('user_divisions', [])

            if not user_divisions:
                st.error("❌ No divisions found for your user. Cannot proceed with unverified identifiers.")
                st.stop()

            # Show division selection
            if len(user_divisions) == 1:
                selected_division_for_unverified = user_divisions[0]
                st.info(f"📍 **Division auto-selected:** {selected_division_for_unverified} (based on your access)")
            else:
                selected_division_for_unverified = st.selectbox(
                    f"Select division for {len(unverified_identifiers)} unverified identifier(s)",
                    options=user_divisions,
                    key=f"unverified_division_{uploaded_file.name}_{uploaded_file.size}",
                    help="All unverified identifiers from this Excel file will be assigned to this division"
                )

            st.warning(f"""
            **Confirmation required:**

            By proceeding, you confirm that:
            - You reviewed the {len(unverified_identifiers)} unverified identifier(s) listed above
            - These identifiers will be assigned to division: **{selected_division_for_unverified}**
            - Skeleton records will be created to enable RLS filtering
            - These will be tracked as manual entries (IDENTIFIER_SOURCE = 'MANUAL_ENTRY')
            """)

            # Checkbox to proceed with unverified identifiers
            proceed_with_unverified = st.checkbox(
                f"✅ I understand these {len(unverified_identifiers)} identifiers are not in master data and want to proceed with division assignment",
                key=f"proceed_unverified_{uploaded_file.name}_{uploaded_file.size}"
            )

            if not proceed_with_unverified:
                st.error("⚠️ Please confirm to proceed, or remove unverified identifiers from the Excel file.")
                st.stop()

            # Store division selection for skeleton creation later
            st.session_state[f"excel_division_{uploaded_file.name}_{uploaded_file.size}"] = selected_division_for_unverified
            st.session_state[f"excel_unverified_{uploaded_file.name}_{uploaded_file.size}"] = unverified_identifiers

            st.success(f"✅ Confirmed: {len(unverified_identifiers)} unverified identifiers will be assigned to {selected_division_for_unverified}")

    # Handle auto_collapse case (after user confirmed and st.rerun() happened)
    # In this case, we need to retrieve stored validation results from session state
    elif auto_collapse and identifiers:
        # Try to retrieve validation results stored from previous run
        division_key = f"excel_division_{uploaded_file.name}_{uploaded_file.size}"
        unverified_key = f"excel_unverified_{uploaded_file.name}_{uploaded_file.size}"

        # These will be used later for skeleton creation
        if division_key in st.session_state and unverified_key in st.session_state:
            unverified_identifiers = st.session_state[unverified_key]
            # Validation results are stored and will be used for skeleton creation

    # Calculate KPIs from the raw data before submitting for validation
    spinner_text = "📊 Calculating KPIs from Excel data..." if not auto_collapse else ""
    with st.spinner(spinner_text):
        # Import assessment service to calculate KPIs
        from SERVICES.assessment_service import AssessmentService

        # Initialize assessment service (uses session state internally)
        if 'assessment_service' not in st.session_state:
            st.session_state.assessment_service = AssessmentService()

        assessment_service = st.session_state.assessment_service

        # Check for Excel formula errors BEFORE assessment calculation
        has_excel_errors, excel_errors = InputValidator.detect_excel_errors(kpi_data)
        if has_excel_errors:
            st.error("❌ **Excel file contains formula errors**")
            st.write("The following fields have Excel formula errors that must be fixed before uploading:")
            st.write("")
            for error in excel_errors:
                st.error(f"  • {error}")
            st.write("")
            st.warning("**Common causes:**")
            st.write("• **#VALUE!** - Wrong type of argument or operand in formula")
            st.write("• **#DIV/0!** - Division by zero")
            st.write("• **#REF!** - Invalid cell reference (deleted row/column)")
            st.write("• **#N/A** - Value not available to formula")
            st.write("")
            st.info("**How to fix:** Open the Excel file, find the cells with errors (highlighted in green), fix the formulas, and upload again.")
            st.session_state.file_upload_state = None
            # Raise exception to mark file as failed in batch processing
            raise ValueError(f"Excel file contains {len(excel_errors)} formula error(s): {', '.join([e.split(':')[0] for e in excel_errors[:3]])}")

        # Convert dict to DataFrame for assessment calculation
        kpi_df = pd.DataFrame([kpi_data])

        # Calculate KPIs for the data
        assessment_results = assessment_service.calculate_assessment(kpi_df, detected_level)

        # Extract KPI results from assessment
        category_results = assessment_results.get('category_results', {})
        calculated_kpi_data = assessment_results.get('kpi_data', {})

        # Add the calculated KPI results to the data
        kpi_data.update(calculated_kpi_data)

        kpis_fulfilled = assessment_results.get('kpis_fulfilled', 0)
        if is_admin and not auto_collapse:
            with st.expander("🔧 [ADMIN ONLY] 🔍 Debug: KPI Calculation", expanded=True):
                st.success(f"✅ KPI Calculation Complete: {kpis_fulfilled}/8 KPIs met")

    # Clean and validate data before submitting
    spinner_text = "🧹 Cleaning and validating data..." if not auto_collapse else ""
    with st.spinner(spinner_text):
        cleaned_kpi_data = clean_kpi_data_for_save(kpi_data)

        # Validate cleaned data before processing
        sanitized_kpi_data, validation_errors, auto_fixes = InputValidator.sanitize_dict(
            cleaned_kpi_data,
            comment_fields=['User_Comment', 'COMMENT'],
            numeric_fields=[
                'Existing_Product_Weight', 'Redesigned_Product_Weight',
                'Product_Total_Weight', 'Packaging_Total_Weight',
                'Product_Sustainable_Material_Mechanical_Recycled',
                'Product_Sustainable_Material_Chemical_Recycled', 'Product_Sustainable_Material_Renewable',
                'Product_Sustainable_Material_Low_Carbon', 'Product_Sustainable_Material_Others',
                'Product_Sustainable_Material_Weight', 'Packaging_Sustainable_Material_Mechanical_Recycled',
                'Packaging_Sustainable_Material_Chemical_Recycled', 'Packaging_Sustainable_Material_Renewable',
                'Product_Sustainable_Material_Low_Carbon', 'Packaging_Sustainable_Material_Others',
                'Reference_Product_Packaging_Weight', 'Market_Entry_Year',
                'Product_Efficiency_Threshold', 'Product_Efficiency_Rate',
                'Product_Takeback_Threshold', 'Product_Takeback_Rate',
                'Product_Recycling_Threshold', 'Product_Recycling_Rate',
                'KPI1_Design', 'KPI2_Sourcing', 'KPI3_Wastetolandfill', 'KPI4_PackagingandLogistics',
                'KPI5_Efficiency', 'KPI6_Lifetime', 'KPI7_Takeback', 'KPI8_Recycling',
                'KPIs_fulfilled', 'KPI_Ratio', 'KPI_Missingtobefilled'
            ],
            skip_validation_fields=['recyclability_details', 'packaging_details', 'Waste_Sites_Details', 'Lifetime_ExtensionServices_Details', 'Site_Location']  # Skip JSON fields and waste site fields (contain special chars)
        )

        if validation_errors:
            st.error("⚠️ **Validation Issues in Excel Data:**")
            for error in validation_errors:
                st.error(f"  • {error}")
            st.warning("Please correct the Excel file and upload again.")
            st.session_state.file_upload_state = None
            return [], detected_hierarchy, detected_level

        # Show auto-fixes to user (not blocking, just informational)
        if auto_fixes:
            st.info(f"**Auto-corrected {len(auto_fixes)} field(s):** " + ", ".join(auto_fixes))

        # Use sanitized data
        cleaned_kpi_data = sanitized_kpi_data

    # Show what data cleaning did (only for admin, and only before confirmation)
    if is_admin and not auto_collapse:
        problem_fields = []
        for key, original_value in kpi_data.items():
            cleaned_value = cleaned_kpi_data.get(key)
            if original_value != cleaned_value:
                problem_fields.append(f"{key}: '{str(original_value)[:50]}...' → {cleaned_value}")

        if problem_fields:
            with st.expander("🔧 [ADMIN ONLY] 🔍 Debug: Data Cleaning Applied", expanded=True):
                st.info(f"🧹 **Data cleaning applied to {len(problem_fields)} field(s):**")
                for field in problem_fields[:5]:  # Show first 5 problem fields
                    st.write(f"  - {field}")
                if len(problem_fields) > 5:
                    st.write(f"  - ... and {len(problem_fields)-5} more")

    # Check if identifiers already have ASSESSMENT data (not just metadata)
    # Use a unique key for this file to track if we've already confirmed
    file_confirmation_key = f"confirmed_{uploaded_file.name}_{uploaded_file.size}"

    # Define assessment-specific fields (actual KPI data, not metadata)
    assessment_fields = [
        'KPI1_Design', 'Design_Comment',
        'KPI2_Recyclability', 'recyclability_details', 'Recyclability_Comment',
        'KPI3_Packaging', 'packaging_details', 'Packaging_Comment',
        'KPI4_Waste_Landfill', 'Waste_Sites_Details', 'Waste_Landfill_Comment',
        'KPI5_Lifetime_Extension', 'Lifetime_ExtensionServices_Details', 'Lifetime_Extension_Comment',
        'KPI6_Takeback', 'Takeback_Comment',
        'KPI7_Recycling', 'Recycling_Comment',
        'KPI8_EcoSolutions', 'EcoSolutions_Comment',
        'ASSESSED_BY', 'ASSESSMENT_DATE'
    ]

    # PERFORMANCE: Use batch query instead of 1360 individual queries
    # Old: 1360 × get_data() = 10-20 minutes
    # New: 1 × get_data_batch() = 5-15 seconds
    existing_assessments = {}  # identifier -> {field: value}

    # Get all existing data in ONE query
    existing_data_df_check = st.session_state.data_service.get_data_batch(
        identifiers, detected_level, detected_hierarchy
    )

    if not existing_data_df_check.empty:
        # Determine identifier column based on hierarchy
        # Note: Database columns are quoted (e.g., '"Product Line 3 Code"'),
        # but pandas DataFrame drops the quotes (e.g., 'Product Line 3 Code')
        if detected_hierarchy == "Offering Tree (CID)":
            id_col_check = 'CID'  # pandas drops quotes
        else:
            # Use actual database column name from data_service, then strip quotes for pandas
            db_col_name = st.session_state.data_service.gpid_hierarchy.get(detected_level, '"GP ID"')
            # Strip surrounding quotes for pandas DataFrame column access
            id_col_check = db_col_name.strip('"')

        # Drop duplicates by identifier before setting index (keep first occurrence)
        # This handles cases where same identifier has multiple records (versions, changelog, etc.)
        existing_data_df_check = existing_data_df_check.drop_duplicates(subset=[id_col_check], keep='first')

        # PERFORMANCE: Convert to dict for fast iteration (avoid slow iterrows)
        existing_lookup_check = existing_data_df_check.set_index(id_col_check).to_dict('index')

        # Process each row to check for assessment data
        for identifier, row_dict in existing_lookup_check.items():
            # Check if it has actual assessment data (not just metadata/hierarchy fields)
            has_assessment_data = False
            assessment_data_found = {}

            for field in assessment_fields:
                value = row_dict.get(field)
                if pd.notna(value) and value not in [None, '', 'None', 'null']:
                    has_assessment_data = True
                    assessment_data_found[field] = value

            if has_assessment_data:
                existing_assessments[identifier] = assessment_data_found

    # Show clear "ready for submission" message to user (not admin-only)
    if not auto_collapse:
        item_count = len(identifiers)
        item_word = "item" if item_count == 1 else "items"
        st.markdown("---")
        st.success(f"✅ **{item_count} {item_word} ready for submission**")

        # Show brief summary
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Items", item_count)
        with col2:
            st.metric("Hierarchy", detected_hierarchy.replace("Product Line (GPID)", "GPID").replace("Offering Tree (CID)", "CID"))
        with col3:
            st.metric("Level", detected_level)

    # Show warning if existing ASSESSMENT data found AND we haven't already confirmed for this file
    if existing_assessments and not st.session_state.get(file_confirmation_key, False):
        st.markdown("---")
        st.warning(f"⚠️ **Assessment Data Will Be Overwritten:** {len(existing_assessments)} identifier(s) already have assessment-specific data")

        st.error("""
        **Important:** These identifiers have been previously assessed with actual KPI data.
        Uploading this Excel file will create change records that replace the existing assessment data.
        """)

        with st.expander("📋 View existing assessment data (what will be overwritten)", expanded=True):
            for identifier, data_found in list(existing_assessments.items())[:5]:  # Show first 5
                st.markdown(f"**{identifier}:**")

                # Group fields by KPI for better readability
                kpi_data = {}
                for field, value in data_found.items():
                    if field.startswith('KPI'):
                        kpi_num = field.split('_')[0]  # e.g., "KPI1"
                        if kpi_num not in kpi_data:
                            kpi_data[kpi_num] = {}
                        kpi_data[kpi_num][field] = value
                    else:
                        # Other assessment fields (ASSESSED_BY, comments, etc.)
                        if 'Other' not in kpi_data:
                            kpi_data['Other'] = {}
                        kpi_data['Other'][field] = value

                # Display grouped by KPI
                for kpi, fields in sorted(kpi_data.items()):
                    if kpi != 'Other':
                        kpi_name = kpi.replace('KPI1', 'Design').replace('KPI2', 'Recyclability').replace('KPI3', 'Packaging').replace('KPI4', 'Waste Landfill').replace('KPI5', 'Lifetime Extension').replace('KPI6', 'Takeback').replace('KPI7', 'Recycling').replace('KPI8', 'EcoSolutions')
                        st.caption(f"  • {kpi_name}: {', '.join([f'{k}={v}' for k, v in fields.items()])}")
                    else:
                        for field, value in fields.items():
                            if field == 'ASSESSED_BY':
                                st.caption(f"  • Assessed by: {value}")
                            elif field == 'ASSESSMENT_DATE':
                                st.caption(f"  • Assessment date: {value}")

                st.markdown("")  # spacing

            if len(existing_assessments) > 5:
                st.caption(f"... and {len(existing_assessments) - 5} more identifier(s) with existing assessment data")

        st.info("""
        **What happens next:**
        - New change records will be created in the change log
        - **Existing pending changes** (if any) will be replaced
        - Changes require **validation approval** before becoming final
        - KPI scores will be **recalculated** with new data
        - Previous assessment data will be **overwritten** after approval
        """)

        proceed = st.checkbox(
            "✅ I understand that existing assessment data will be overwritten and want to proceed",
            key=f"overwrite_confirm_{uploaded_file.name}"
        )

        if not proceed:
            st.stop()
        else:
            # PERFORMANCE FIX: Mark file as processed NOW (before rerun) to prevent O(n²) reprocessing
            # This ensures that when st.rerun() restarts the script, this file will be skipped
            st.session_state.batch_processed_files.add(file_processing_key)
            logger.info(f"Marked file as confirmed (before rerun): {uploaded_file.name}")

            # Store the confirmation in session state to hide processing details on rerun
            st.session_state[file_confirmation_key] = True
            # Set flag to collapse all debug sections
            st.session_state['hide_upload_details'] = True
            # Rerun immediately to avoid ghosting effect from intermediate content
            st.rerun()

    # Submit changes for validation (4-eye principle)
    # Initialize change_log_service if not already present
    if 'change_log_service' not in st.session_state:
        from SERVICES.change_log_service import ChangeLogService
        from snowflake.snowpark.context import get_active_session
        session = get_active_session()
        st.session_state.change_log_service = ChangeLogService(session)

    change_log_service = st.session_state.change_log_service
    changes_submitted = 0
    success_count = 0

    # PERFORMANCE OPTIMIZATION: Use batch operations instead of loops
    # Old: 17 get_data queries + 850 individual INSERTs = 1,717 database operations
    # New: 1 batch query + 1 batch INSERT = 2 database operations (850x speedup!)

    # Show progress indicator for large batches (>100 items)
    show_field_progress = len(identifiers) > 100
    if show_field_progress:
        field_progress_container = st.container()
        with field_progress_container:
            st.info(f"⏳ **Step 1/2: Collecting field changes...** Processing {len(identifiers)} identifiers")
            st.markdown(f"""
            - **Status:** Comparing Excel data with existing database records
            - **Fields per identifier:** ~{len(cleaned_kpi_data)} fields

            ⏳ This will take 1-2 minutes. Please wait, do not refresh the page.
            """)
            field_progress_bar = st.progress(0, text="Starting...")
            field_status_text = st.empty()

    spinner_text = "📝 Preparing changes for validation..." if len(identifiers) > 1 else "📝 Submitting assessment for validation..."
    with st.spinner(spinner_text):
        # Step 1: Get existing data for all identifiers in ONE query (batch)
        existing_data_df = st.session_state.data_service.get_data_batch(
            identifiers, detected_level, detected_hierarchy
        )

        # Create lookup by identifier for fast access
        existing_data_lookup = {}
        if not existing_data_df.empty:
            # Determine identifier column based on hierarchy
            # Note: Database columns are quoted (e.g., '"Product Line 3 Code"'),
            # but pandas DataFrame drops the quotes (e.g., 'Product Line 3 Code')
            if detected_hierarchy == "Offering Tree (CID)":
                id_col = 'CID'  # pandas drops quotes
            else:
                # For GPID, use actual database column name from data_service, then strip quotes
                db_col_name = st.session_state.data_service.gpid_hierarchy.get(detected_level, '"GP ID"')
                # Strip surrounding quotes for pandas DataFrame column access
                id_col = db_col_name.strip('"')

            # Drop duplicates by identifier before setting index (keep first occurrence)
            # This handles cases where same identifier has multiple records (versions, changelog, etc.)
            existing_data_df = existing_data_df.drop_duplicates(subset=[id_col], keep='first')

            # Debug: Show what column we're looking for
            if is_admin:
                st.write(f"🔧 [DEBUG] Looking for identifier column: `{id_col}`")
                st.write(f"🔧 [DEBUG] DataFrame columns: {list(existing_data_df.columns)}")
                st.write(f"🔧 [DEBUG] DataFrame shape: {existing_data_df.shape}")

            # PERFORMANCE OPTIMIZATION: Use set_index() instead of iterrows() for 100x speedup
            # Old method: iterrows() took 30-60 seconds for 1360 rows
            # New method: set_index() takes < 1 second
            try:
                if id_col in existing_data_df.columns:
                    # Fast path: Use pandas built-in indexing (milliseconds instead of seconds)
                    existing_data_lookup = existing_data_df.set_index(id_col).to_dict('index')
                    if is_admin:
                        st.write(f"🔧 [DEBUG] ⚡ Built lookup dictionary using fast set_index() method ({len(existing_data_lookup)} items)")
                else:
                    # Column not found - show error
                    if is_admin:
                        st.error(f"🔧 [DEBUG] Column `{id_col}` not found in DataFrame. Available: {list(existing_data_df.columns)[:10]}")
            except Exception as e:
                # Fallback to slow method if fast method fails
                if is_admin:
                    st.warning(f"🔧 [DEBUG] Fast lookup build failed ({str(e)}), falling back to iterrows() method")
                # Note: Fallback stores Series objects, which work differently than dicts
                # The comparison code below handles both cases
                for _, row in existing_data_df.iterrows():
                    identifier_value = row.get(id_col)
                    if identifier_value:
                        existing_data_lookup[identifier_value] = row.to_dict()  # Convert to dict for consistency

        # Step 2: Collect all changes across all identifiers
        all_changes = []
        identifiers_with_changes = set()

        for idx, identifier in enumerate(identifiers):
            # Update progress every 10 items (more frequent updates for better UX)
            if show_field_progress and idx % 10 == 0:
                progress_pct = int((idx / len(identifiers)) * 100)
                field_progress_bar.progress(progress_pct / 100, text=f"Processing identifier {idx + 1}/{len(identifiers)}...")
                field_status_text.text(f"Current: {identifier}")

            existing_row = existing_data_lookup.get(identifier)
            is_new_record = existing_row is None

            # Determine the correct hierarchy level for this identifier
            # For MIXED_CID_LEVELS (from PL code expansion), each CID has its own level
            if is_mixed_cid_levels and identifier in cid_tree_level_map:
                identifier_level = cid_tree_level_map[identifier].get('cid_level', 'CID Level 5')
            else:
                identifier_level = detected_level

            for field, new_value in cleaned_kpi_data.items():
                # Skip metadata and summary fields
                if field in ['ASSESSMENT_STATUS', 'ASSESSMENT_HIERARCHY_LEVEL',
                           'identifiers', 'validation', 'hierarchy_model',
                           'hierarchy_level', 'assessment_type',
                           'KPIs_fulfilled', 'KPI_Ratio']:
                    continue

                # Get old value if exists
                # Note: existing_row is a dict (from to_dict('index')), not a Series
                old_value = None
                if not is_new_record and field in existing_row:
                    old_value = existing_row.get(field) if not pd.isna(existing_row.get(field)) else None

                # Only log if there's actually a change (or it's a new record)
                if is_new_record or old_value != new_value:
                    # Get division from existing data if available
                    # Handle both 'Division' and 'DIVISION' (Snowflake column name case varies)
                    item_division = None
                    if existing_row:
                        item_division = existing_row.get('TEMP_DIVISION') or existing_row.get('Division') or existing_row.get('DIVISION')
                    # For PL code expansion, also get division from cid_tree_level_map
                    if not item_division and identifier in cid_tree_level_map:
                        item_division = cid_tree_level_map[identifier].get('division')

                    all_changes.append({
                        'hierarchy_model': detected_hierarchy,
                        'hierarchy_level': identifier_level,  # Use individual CID level
                        'identifier': identifier,
                        'field_updated': field,
                        'old_value': old_value,
                        'new_value': new_value,
                        'user_comment': f"Excel upload: {uploaded_file.name}",
                        'assessment_type': "Excel Upload",
                        'file_path': uploaded_file.name,
                        'division': item_division,
                        'source_identifier': identifier,  # Same as identifier for direct assessment
                        'source_hierarchy_level': identifier_level,  # Use individual CID level
                        'batch_id': f"{uploaded_file.name}_{uploaded_file.size}"  # Group by file upload
                    })
                    identifiers_with_changes.add(identifier)

        # Complete field collection progress and clean up
        if show_field_progress:
            field_progress_bar.progress(100, text="Complete!")
            import time
            time.sleep(0.3)  # Brief pause to show completion
            field_progress_container.empty()  # Clear progress UI

        changes_submitted = len(all_changes)
        success_count = len(identifiers_with_changes)

        # Debug: Show collection results
        if is_admin:
            st.write(f"🔧 [DEBUG] Collected {changes_submitted} changes from {len(identifiers)} identifiers")
            st.write(f"🔧 [DEBUG] Identifiers with changes: {identifiers_with_changes}")
            st.write(f"🔧 [DEBUG] File name: '{uploaded_file.name}'")
            st.write(f"🔧 [DEBUG] File size: {uploaded_file.size}")
            if all_changes and len(all_changes) > 0:
                st.write(f"🔧 [DEBUG] Sample change (first one):")
                st.write(f"  - file_path: '{all_changes[0].get('file_path')}'")
                st.write(f"  - identifier: '{all_changes[0].get('identifier')}'")
                st.write(f"  - field_updated: '{all_changes[0].get('field_updated')}'")

    # Step 2.5: Create skeleton records for unverified identifiers BEFORE changelog insert
    # This ensures that when the changelog is created, the identifiers have division metadata
    # for proper RLS filtering in the validation tab
    division_key = f"excel_division_{uploaded_file.name}_{uploaded_file.size}"
    unverified_key = f"excel_unverified_{uploaded_file.name}_{uploaded_file.size}"

    excel_division = st.session_state.get(division_key)
    unverified_ids_from_validation = st.session_state.get(unverified_key, [])

    # Admin debug: Show skeleton creation parameters
    if is_admin:
        st.write(f"🔧 [DEBUG] Skeleton creation check:")
        st.write(f"  - division_key: `{division_key}`")
        st.write(f"  - excel_division from session: `{excel_division}`")
        st.write(f"  - unverified_key: `{unverified_key}`")
        st.write(f"  - unverified_ids from session: {unverified_ids_from_validation}")
        st.write(f"  - identifiers to process: {identifiers}")

    if unverified_ids_from_validation and excel_division:
        with st.spinner(f"Creating skeleton records for {len(unverified_ids_from_validation)} unverified identifier(s)..."):
            from COMPONENTS.sidebar import _create_manual_entry_skeleton

            # Extract BA code from division (first 2 characters)
            ba_code = excel_division[:2] if len(excel_division) >= 2 else excel_division

            skeletons_created = 0
            skeleton_errors = []

            for unverified_id in unverified_ids_from_validation:
                # Only create skeleton if this identifier is in the list being processed
                if unverified_id in identifiers:
                    try:
                        if is_admin:
                            st.write(f"🔧 [DEBUG] Creating skeleton for `{unverified_id}`:")
                            st.write(f"  - hierarchy_model: {detected_hierarchy}")
                            st.write(f"  - hierarchy_level: {detected_level}")
                            st.write(f"  - temp_division: {excel_division}")
                            st.write(f"  - temp_ba: {ba_code}")

                        _create_manual_entry_skeleton(
                            identifier=unverified_id,
                            hierarchy_model=detected_hierarchy,
                            hierarchy_level=detected_level,
                            temp_division=excel_division,
                            temp_ba=ba_code,
                            temp_pg=None  # Excel doesn't capture product group
                        )
                        skeletons_created += 1

                        if is_admin:
                            st.write(f"  ✅ Skeleton created successfully")
                    except Exception as e:
                        skeleton_errors.append(f"{unverified_id}: {str(e)}")
                        logger.warning(f"Could not create skeleton for {unverified_id}: {str(e)}")
                        if is_admin:
                            st.error(f"  ❌ Skeleton creation failed: {str(e)}")

            if skeletons_created > 0:
                st.success(f"✅ Created {skeletons_created} skeleton record(s) for unverified identifiers with division: {excel_division}")

            if skeleton_errors and is_admin:
                with st.expander(f"⚠️ [ADMIN] Skeleton creation errors ({len(skeleton_errors)})", expanded=False):
                    for error in skeleton_errors[:10]:  # Show first 10
                        st.warning(error)

        # Clean up session state after use
        if division_key in st.session_state:
            del st.session_state[division_key]
        if unverified_key in st.session_state:
            del st.session_state[unverified_key]

    # Step 3: Insert all changes at once with batch operation
    if all_changes:
        # Show clear progress indicator for large batches
        if changes_submitted > 100:
            # For large uploads, show a prominent status box
            status_container = st.container()
            with status_container:
                st.info(f"⏳ **Step 2/3: Saving field changes to database...** {changes_submitted} changes for {success_count} items")
                st.markdown(f"""
                - **Status:** Writing to database (batch insert)
                - **Estimated time:** 30-60 seconds

                ⏳ Please wait, do not refresh the page.
                """)
                progress_bar = st.progress(0, text="Preparing batch insert...")

        with st.spinner(f"💾 Saving {changes_submitted} change(s) for {success_count} identifier(s)..."):
            if is_admin:
                st.write(f"🔧 [DEBUG] Calling add_changes_batch with {len(all_changes)} changes...")

            # Define progress callback for large batches
            if changes_submitted > 100:
                import time
                start_time = time.time()

                def update_progress(completed, total):
                    """Update progress bar and text with real-time status"""
                    progress_pct = completed / total
                    elapsed = time.time() - start_time
                    progress_bar.progress(progress_pct, text=f"💾 Inserted {completed:,} / {total:,} changes... ({elapsed:.1f}s elapsed)")

                # Initial progress
                progress_bar.progress(0, text="Preparing batch insert...")

                # Execute with progress callback
                result = change_log_service.add_changes_batch(all_changes, progress_callback=update_progress)

                # Complete
                progress_bar.progress(1.0, text="Complete!")
                # Clear the status container
                status_container.empty()
            else:
                # Small batches - no progress callback needed
                result = change_log_service.add_changes_batch(all_changes)

            if is_admin:
                st.write(f"🔧 [DEBUG] Batch insert returned: {result}")

            st.success(f"✅ Submitted {success_count} item(s) for validation ({changes_submitted} field changes)")
    else:
        if is_admin:
            st.warning(f"🔧 [DEBUG] No changes collected! all_changes is empty.")

    if changes_submitted > 0:
        # Upload file to stage for audit trail
        try:
            file_content = uploaded_file.getvalue()
            # Upload for the first identifier to get stage path (file is saved once, not per identifier)
            if identifiers:
                # Get division from session state (set during validation for unverified IDs)
                division_key = f"excel_division_{uploaded_file.name}_{uploaded_file.size}"
                upload_division = st.session_state.get(division_key)

                # Only pass division if it's explicitly set (for unverified identifiers)
                # For verified identifiers, let save_to_stage look it up
                if upload_division:
                    stage_path = st.session_state.excel_service.save_to_stage(
                        file_content,
                        uploaded_file.name,
                        identifiers[0],
                        detected_level,
                        division=upload_division,
                        hierarchy_model=detected_hierarchy
                    )
                else:
                    stage_path = st.session_state.excel_service.save_to_stage(
                        file_content,
                        uploaded_file.name,
                        identifiers[0],
                        detected_level,
                        hierarchy_model=detected_hierarchy
                    )

                # Batch insert audit entries for ALL identifiers
                if stage_path:
                    if is_admin:
                        st.info(f"🔧 [DEBUG] About to call batch_insert_audit_entries with {len(identifiers)} identifiers")
                        st.info(f"🔧 [DEBUG] stage_path: {stage_path}")
                        st.info(f"🔧 [DEBUG] upload_division: {upload_division}")

                    audit_count = st.session_state.excel_service.batch_insert_audit_entries(
                        identifiers=identifiers,
                        filename=uploaded_file.name,
                        stage_path=stage_path,
                        hierarchy_level=detected_level,
                        hierarchy_model=detected_hierarchy,
                        division=upload_division
                    )

                    if is_admin:
                        with st.expander("🔧 [ADMIN ONLY] 🔍 Debug: Stage Upload", expanded=not auto_collapse):
                            st.info(f"📁 File saved to stage: {stage_path}")
                            st.info(f"📝 Audit entries created: {audit_count} of {len(identifiers)} identifiers")
                            if audit_count == 0:
                                st.error(f"⚠️ [DEBUG] batch_insert_audit_entries returned 0! Expected {len(identifiers)}")
                            elif audit_count != len(identifiers):
                                st.warning(f"⚠️ [DEBUG] Partial insert: {audit_count} of {len(identifiers)}")

                        # Show division lookup debug info
                        if 'division_lookup_debug' in st.session_state and st.session_state.division_lookup_debug:
                            with st.expander("🔧 [ADMIN ONLY] 🔍 Debug: Division Lookup", expanded=True):
                                st.write("**Division Lookup Details:**")
                                for idx, debug_info in enumerate(st.session_state.division_lookup_debug):
                                    st.write(f"**Lookup #{idx + 1}:**")
                                    st.json(debug_info)
                                # Clear after displaying
                                st.session_state.division_lookup_debug = []
        except Exception as e:
            st.warning(f"⚠️ File uploaded but could not save to stage: {str(e)}")

        # Auto-run assessment for saved identifiers
        if success_count > 10:
            # Show enhanced progress indicator for large batches
            assessment_status_container = st.container()
            with assessment_status_container:
                st.info(f"🎯 **Step 3/3: Calculating KPI scores...** Processing {success_count} items")
                st.markdown(f"""
                - **Status:** Running circularity assessments (batch optimized!)
                - **Estimated time:** 5-10 seconds (was 2-5 minutes!)

                ⏳ Please wait, do not refresh the page.
                """)
                assessment_progress_bar = st.progress(0, text="Preparing assessment calculations...")

            with st.spinner(f"🎯 Calculating KPI scores for {success_count} item(s)..."):
                # Update progress
                assessment_progress_bar.progress(30, text="Processing circularity metrics...")

                auto_run_assessments_and_save(identifiers, detected_level, detected_hierarchy, cid_tree_level_map)

                # Complete progress
                assessment_progress_bar.progress(100, text="Complete!")
                # Clear the status container
                assessment_status_container.empty()
        else:
            # Silent for small batches
            auto_run_assessments_and_save(identifiers, detected_level, detected_hierarchy, cid_tree_level_map)

        # Show concise success message
        st.success(f"✅ **{uploaded_file.name}** processed successfully")

        if is_admin:
            with st.expander("🔧 [ADMIN ONLY] 🔍 Debug: Processing Details", expanded=not auto_collapse):
                st.info(f"📝 {changes_submitted} change(s) across {success_count} identifier(s) recorded")
                st.info(f"🎯 Assessment calculated and saved")
    else:
        st.info("ℹ️ No changes detected - data matches current database records")
        success_count = 0

    # Return information needed for batch processing
    # Only return identifiers if they were actually saved
    saved_identifiers = identifiers if success_count > 0 else []

    # PERFORMANCE FIX: Mark this file as fully processed to prevent reprocessing on rerun
    # This prevents O(n²) behavior when st.rerun() is called during batch uploads
    processing_result = (saved_identifiers, detected_hierarchy, detected_level)
    st.session_state.batch_processed_files.add(file_processing_key)
    st.session_state[f"result_{file_processing_key}"] = processing_result
    logger.info(f"Marked file as processed: {uploaded_file.name}")

    # CLEANUP: Clear PL expansion session state keys to prevent infinite rerun loop
    # These keys are set when user confirms PL code expansion and should be cleared after processing
    file_key_suffix = f"{uploaded_file.name}_{uploaded_file.size}"
    pl_expansion_key = f"pl_expansion_{file_key_suffix}"
    pl_expanded_cids_key = f"pl_expanded_cids_{file_key_suffix}"
    if pl_expansion_key in st.session_state:
        del st.session_state[pl_expansion_key]
        logger.info(f"Cleared PL expansion key: {pl_expansion_key}")
    if pl_expanded_cids_key in st.session_state:
        del st.session_state[pl_expanded_cids_key]
        logger.info(f"Cleared PL expanded CIDs key: {pl_expanded_cids_key}")

    return processing_result


def process_excel_upload(uploaded_file, hierarchy_level, delta_mode):
    """Process uploaded Excel file"""
    
    file_content = uploaded_file.getvalue()
    filename = uploaded_file.name
    
    # Create a unique file identifier
    file_hash = hash(file_content)
    
    # Check if we already processed this file
    if st.session_state.get('last_processed_file') == file_hash:
        if st.session_state.get('file_save_complete', False):
            st.info("This file has been processed and saved.")

            # Offer to run assessment on the saved data
            if st.button("🎯 Run Assessment on Saved Data", type="primary"):
                st.balloons()
                st.session_state.show_assessment_message = True
                st.rerun()
            return
        elif st.session_state.get('validation_submitted', False):
            # File was processed - already submitted for validation
            st.success("✅ File data has been saved and submitted for validation!")
            st.info("💡 To view assessment details, use the sidebar to select the identifier and click 'Show Assessment'.")
            return
        elif st.session_state.get('cached_excel_data'):
            # File is being processed but we have cached data - use it to avoid re-extraction
            data = st.session_state.cached_excel_data
        else:
            # Still processing and no cached data
            st.warning("Processing in progress or incomplete. Re-extracting data...")
            # Continue with extraction below
    else:
        # New file - need to extract
        pass

    # Extract from Excel only if we don't have cached data
    if not st.session_state.get('cached_excel_data') or st.session_state.get('last_processed_file') != file_hash:
        with st.spinner("Reading and validating Excel file..."):
            data = st.session_state.excel_service.extract_from_excel(uploaded_file)

        # Cache the extracted data
        st.session_state.cached_excel_data = data
    else:
        # Use cached data
        data = st.session_state.cached_excel_data
    
    # Mark file as being processed (not complete yet)
    st.session_state.last_processed_file = file_hash
    st.session_state.file_save_complete = False
    
    # Store for assessment
    st.session_state.excel_assessment_data = data.get('kpi_data', {})
    
    # Get extracted info
    excel_identifiers = data.get('identifiers', [])
    excel_hierarchy_model = data.get('hierarchy_model')
    excel_hierarchy_level = data.get('hierarchy_level')
    
    # Update session state
    if excel_hierarchy_model:
        st.session_state.hierarchy_model = excel_hierarchy_model
    
    if excel_hierarchy_level:
        st.session_state.current_hierarchy = excel_hierarchy_level
    
    # Display extracted info
    st.markdown("### 📋 Excel File Summary")
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.metric("Hierarchy Model", excel_hierarchy_model)
    with col2:
        st.metric("Assessment Level", excel_hierarchy_level)
    with col3:
        st.metric("Items to Process", len(excel_identifiers))
    
    if excel_identifiers:
        st.success(f"✅ Found {len(excel_identifiers)} valid identifier(s)")
        
        # Continue with save
        check_and_save_excel_data(
            excel_identifiers,
            excel_hierarchy_level,
            data,  # Pass full data dict (includes validation and kpi_data)
            file_content,  # Now this is defined
            filename,      # And this too
            delta_mode
        )
    else:
        st.error("No valid identifiers to process")


def check_and_save_excel_data(identifiers, hierarchy_level, data, file_content, filename, delta_mode):
    """Check for existing assessments and save Excel data"""
    st.markdown("### 🔍 Checking for Existing Assessments")
    
    # Get hierarchy model from session or data
    hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')
    
    # Use excel_service instead of data_service
    existing_assessments = st.session_state.excel_service.check_existing_assessments(
        identifiers, 
        hierarchy_level,
        hierarchy_model
    )
    
    if not existing_assessments.empty:
        handle_existing_assessments(existing_assessments, identifiers, hierarchy_level)
        
        proceed_option = st.radio(
            "Select action:",
            [
                "🔍 Update existing assessments (Delta mode)",
                "🔄 Overwrite with new data (Full replacement)",
                "❌ Cancel upload"
            ],
            index=0
        )
        
        if proceed_option == "❌ Cancel upload":
            st.info("Upload cancelled. No changes made.")
            return
        elif proceed_option == "🔄 Overwrite with new data (Full replacement)":
            delta_mode = False
            st.warning("⚠️ Full overwrite mode - all data will be replaced")
    else:
        st.success("✅ No existing assessments found - ready to upload")
    
    save_excel_data(identifiers, hierarchy_level, data, file_content, filename, delta_mode)


def handle_existing_assessments(existing_assessments, identifiers, hierarchy_level):
    """Display existing assessment details"""
    st.warning(f"⚠️ Found {len(existing_assessments)} existing assessment(s)")
    
    with st.expander("View existing assessments", expanded=True):
        for identifier in identifiers:
            existing_for_id = existing_assessments[
                existing_assessments['IDENTIFIER'] == identifier
            ]
            
            if not existing_for_id.empty:
                display_existing_assessment(existing_for_id.iloc[0], identifier, hierarchy_level)


def display_existing_assessment(latest, identifier, hierarchy_level):
    """Display details of an existing assessment"""
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Identifier", identifier)
    with col2:
        status = latest.get('ASSESSMENT_STATUS', 'Unknown')
        st.metric("Status", status)
    with col3:
        kpis = latest.get('KPIs_fulfilled', 0)
        st.metric("KPIs", f"{kpis}/8")
    with col4:
        date = latest.get('ASSESSMENT_DATE')
        if pd.notna(date):
            st.metric("Last Assessed", date.strftime('%Y-%m-%d'))
    
    # Check for previous files in stage
    stage_files = st.session_state.excel_service.get_stage_files(identifier, hierarchy_level)
    
    if stage_files:
        st.info(f"📁 {len(stage_files)} previous file(s) in stage")
        if st.checkbox(f"Show files for {identifier}", key=f"files_{identifier}"):
            for file in stage_files[-3:]:
                st.text(f"  • {file['name']} ({file['size']} bytes)")


def save_excel_data(identifiers, hierarchy_level, data, file_content, filename, delta_mode):
    """Save Excel data to database with 4-eye principle"""
    st.markdown("---")
    st.markdown("### 📊 Assessment Data Ready for Submission")

    assessment_type = data.get('assessment_type') or data.get('type', 'unknown')
    is_cid = (st.session_state.get('hierarchy_model') == "Offering Tree (CID)")

    # Clarify what's being submitted
    st.info("🎯 **What you're submitting**: The Excel file contains completed assessment KPIs and scores that will be validated and saved to the database.")

    if assessment_type == 'item_level':
        st.success(f"✅ Extracted assessment data for {len(identifiers)} {'CIDs' if is_cid else 'GP IDs'}")
    else:
        lvl = 'CID' if is_cid else (hierarchy_level or '')
        st.success(f"✅ Extracted assessment data for {len(identifiers)} {lvl}(s)")

    # Show what assessment data was found
    if 'kpi_data' in data or any(key for key in data.keys() if key.startswith('KPI')):
        st.info("📋 **Assessment components found**: KPI scores, assessment status, and evaluation results")

    # Add comment for 4-eye principle
    excel_comment = st.text_area(
        "Justification for this assessment submission (required)",
        placeholder="Please explain the source of this assessment data and why it should be applied...",
        help="Describe the assessment method, data sources, and validation rationale for the 4-eye review process"
    )

    if st.button("💾 Submit Assessment for Validation", type="primary"):
        if not excel_comment or len(excel_comment.strip()) < 10:
            st.error("Please provide a meaningful justification (at least 10 characters)")
            return
        save_all_items(identifiers, hierarchy_level, data, file_content, filename, delta_mode, excel_comment)


def save_all_items(identifiers, hierarchy_level, data, file_content, filename, delta_mode, user_comment):
    """Save all items with progress tracking - unified for both GPID and CID"""
    progress = st.progress(0)
    status_text = st.empty()

    results = {
        'new': 0,
        'updated': 0,
        'unchanged': 0,
        'failed': 0,
        'staged': 0
    }

    # Get hierarchy model
    hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')

    # Handle MIXED_CID_LEVELS from PL code expansion
    # Each CID has its own tree level stored in cid_tree_level_map
    cid_tree_level_map = data.get('cid_tree_level_map', {})
    is_mixed_levels = (hierarchy_level == 'MIXED_CID_LEVELS')

    # Admin debug: Show what's in data
    from config import is_current_user_admin
    is_admin = is_current_user_admin()
    if is_admin:
        st.write(f"🔧 [DEBUG save_all_items] data type: {type(data)}")
        st.write(f"🔧 [DEBUG save_all_items] data keys: {list(data.keys()) if isinstance(data, dict) else 'Not a dict'}")

    # Build division mapping from validation details to avoid redundant lookups
    # validation details contain Division for each verified identifier
    division_map = {}
    if 'validation' in data and 'details' in data['validation']:
        # Admin debug: Show validation details structure
        from config import is_current_user_admin
        is_admin = is_current_user_admin()
        if is_admin:
            st.write(f"🔧 [DEBUG] Building division map from validation details...")
            st.write(f"  - validation exists: {'validation' in data}")
            st.write(f"  - details exists: {'details' in data.get('validation', {})}")
            st.write(f"  - details count: {len(data.get('validation', {}).get('details', []))}")
            if data.get('validation', {}).get('details'):
                st.write(f"  - Sample detail keys: {list(data['validation']['details'][0].keys())[:10]}")

        for detail in data['validation']['details']:
            identifier = detail.get('IDENTIFIER') or detail.get('CID') or detail.get('GP_ID')
            division = detail.get('Division')
            if identifier and division:
                division_map[identifier] = division

        if is_admin:
            st.write(f"🔧 [DEBUG] Division map built: {len(division_map)} entries")
            if division_map:
                st.write(f"  - Sample: {list(division_map.items())[0]}")

    # Determine if we should inherit to children
    # For CID: Check if we're at the deepest level (CID Level 8) dynamically
    if hierarchy_model == "Offering Tree (CID)":
        from config import CID_HIERARCHY_LEVELS
        is_deepest_cid_level = (hierarchy_level == CID_HIERARCHY_LEVELS[-1])  # CID Level 8
        inherit = not is_deepest_cid_level
    else:
        # For GPID: Use existing logic (GP ID is deepest level)
        inherit = (hierarchy_level != "GP ID")

    # CREATE SKELETON RECORDS for unverified identifiers from Excel upload
    # This ensures validation tab shows correct division instead of "Unknown"
    unverified_identifiers = data.get('unverified_identifiers', [])
    excel_upload_division = data.get('excel_upload_division')

    if unverified_identifiers and excel_upload_division:
        status_text.text(f"Creating skeleton records for {len(unverified_identifiers)} unverified identifier(s)...")

        # Import skeleton creation function from sidebar
        from COMPONENTS.sidebar import _create_manual_entry_skeleton

        # Extract BA code from division (first 2 characters)
        ba_code = excel_upload_division[:2] if len(excel_upload_division) >= 2 else excel_upload_division

        skeletons_created = 0
        for unverified_id in unverified_identifiers:
            # Only create skeleton if this identifier is in the list to be saved
            if unverified_id in identifiers:
                try:
                    _create_manual_entry_skeleton(
                        identifier=unverified_id,
                        hierarchy_model=hierarchy_model,
                        hierarchy_level=hierarchy_level,
                        temp_division=excel_upload_division,
                        temp_ba=ba_code,
                        temp_pg=None  # Excel doesn't capture product group
                    )
                    skeletons_created += 1
                except Exception as e:
                    st.warning(f"⚠️ Could not create skeleton for {unverified_id}: {str(e)}")

        if skeletons_created > 0:
            st.success(f"✅ Created {skeletons_created} skeleton record(s) for unverified identifiers")

        status_text.text("Skeleton records created, now saving assessment data...")

     # Extract just the KPI data if it's nested
    if 'kpi_data' in data:
        kpi_data = data['kpi_data']
    else:
        # Filter out metadata fields
        kpi_data = {k: v for k, v in data.items() 
                   if k not in ['identifiers', 'validation', 'hierarchy_model', 
                               'hierarchy_level', 'assessment_type', 'assessment_identifiers']}
    
    # Initialize change log service for 4-eye principle
    from SERVICES import ChangeLogService
    from snowflake.snowpark.context import get_active_session
    if 'change_log_service' not in st.session_state:
        session = get_active_session()
        st.session_state.change_log_service = ChangeLogService(session)

    change_service = st.session_state.change_log_service
    changes_submitted = 0

    for idx, identifier_to_save in enumerate(identifiers):
        # Determine the correct hierarchy level for this identifier
        # For MIXED_CID_LEVELS (from PL code expansion), each CID has its own level
        if is_mixed_levels and identifier_to_save in cid_tree_level_map:
            identifier_hierarchy_level = cid_tree_level_map[identifier_to_save].get('cid_level', 'CID Level 5')
            if is_admin and idx == 0:
                st.info(f"🔧 [DEBUG] Using individual CID levels from PL code expansion")
        else:
            identifier_hierarchy_level = hierarchy_level

        status_text.text(f"Processing {identifier_hierarchy_level}: {identifier_to_save}")
        progress.progress((idx + 1) / len(identifiers))

        # Save to stage first with proper error handling
        try:
            # Get division from validation details to avoid redundant lookup
            identifier_division = division_map.get(identifier_to_save)

            # For PL code expansion, also get division from cid_tree_level_map if not in division_map
            if not identifier_division and identifier_to_save in cid_tree_level_map:
                identifier_division = cid_tree_level_map[identifier_to_save].get('division')

            # Admin debug: Show division source
            from config import get_system_admins_from_db, SYSTEM_ADMINS
            username = st.session_state.get('username', '').lower()
            if 'data_service' in st.session_state:
                admins = get_system_admins_from_db(st.session_state.data_service.session)
            else:
                admins = [admin.lower() for admin in SYSTEM_ADMINS]
            is_admin = username in admins

            # Pass division if available (from validation) to avoid re-querying
            if identifier_division:
                if is_admin and idx == 0:  # Only show for first identifier to avoid spam
                    st.info(f"🔧 [ADMIN ONLY] Using division from validation (no database lookup needed): {identifier_division}")
                stage_path = st.session_state.excel_service.save_to_stage(
                    file_content, filename, identifier_to_save, identifier_hierarchy_level,
                    division=identifier_division,
                    hierarchy_model=hierarchy_model
                )
            else:
                # Fallback: let save_to_stage look it up (for unverified identifiers)
                if is_admin and idx == 0:  # Only show for first identifier
                    st.info(f"🔧 [ADMIN ONLY] Division not in validation details - save_to_stage will look it up")
                stage_path = st.session_state.excel_service.save_to_stage(
                    file_content, filename, identifier_to_save, identifier_hierarchy_level,
                    hierarchy_model=hierarchy_model
                )

            if stage_path:
                results['staged'] += 1

                # Show admin-only debug info for stage path
                from config import get_system_admins_from_db, SYSTEM_ADMINS
                username = st.session_state.get('username', '').lower()
                if 'data_service' in st.session_state:
                    admins = get_system_admins_from_db(st.session_state.data_service.session)
                else:
                    admins = [admin.lower() for admin in SYSTEM_ADMINS]
                is_admin = username in admins

                if is_admin:
                    st.info(f"🔧 [ADMIN ONLY] 📁 File saved to stage: {stage_path}")

                    # Show division lookup debug info
                    if 'division_lookup_debug' in st.session_state and st.session_state.division_lookup_debug:
                        with st.expander("🔧 [ADMIN ONLY] 🔍 Debug: Division Lookup", expanded=True):
                            st.write("**Division Lookup Details:**")
                            for idx, debug_info in enumerate(st.session_state.division_lookup_debug):
                                st.write(f"**Lookup #{idx + 1}:**")
                                st.json(debug_info)
                            # Clear after displaying
                            st.session_state.division_lookup_debug = []
            else:
                st.warning(f"⚠️ Could not save file to stage for {identifier_to_save}, continuing with change log...")
        except Exception as e:
            st.error(f"❌ Stage save failed for {identifier_to_save}: {str(e)}")
            # Continue with change log even if stage fails

        # Instead of direct save, submit changes to change log for validation
        try:
            # Get current data for comparison
            current_data = st.session_state.data_service.get_data(
                identifier_to_save, identifier_hierarchy_level, hierarchy_model
            )

            item_changes = 0
            for field, new_value in kpi_data.items():
                if field in ['ASSESSMENT_STATUS', 'ASSESSMENT_HIERARCHY_LEVEL',
                           'identifiers', 'validation', 'hierarchy_model',
                           'hierarchy_level', 'assessment_type',
                           'KPIs_fulfilled', 'KPI_Ratio',
                           'cid_tree_level_map', 'pl_codes_expanded', 'original_pl_codes']:  # Skip PL expansion metadata
                    continue  # Skip metadata and summary fields

                old_value = None
                if not current_data.empty and field in current_data.columns:
                    old_value = current_data.iloc[0][field] if not pd.isna(current_data.iloc[0][field]) else None

                # Only log if there's actually a change
                if old_value != new_value:
                    change_id = change_service.add_change_to_log(
                        hierarchy_model=hierarchy_model,
                        hierarchy_level=identifier_hierarchy_level,
                        identifier=identifier_to_save,
                        field_updated=field,
                        old_value=old_value,
                        new_value=new_value,
                        user_comment=user_comment,
                        assessment_type="Excel Upload",
                        file_path=stage_path
                    )
                    if change_id:
                        item_changes += 1
                        changes_submitted += 1

            if item_changes > 0:
                results['updated'] += 1
            else:
                results['unchanged'] += 1

        except Exception as e:
            st.error(f"Error submitting changes for {identifier_to_save}: {str(e)}")
            results['failed'] += 1
    
    display_save_results(results, progress, status_text)
    
    # Show submission results with workflow guidance
    if changes_submitted > 0:
        st.success(f"✅ Data saved! {changes_submitted} change(s) recorded.")

        # Auto-run assessment for saved identifiers
        st.info("🎯 Running assessment to calculate KPI scores...")

        auto_run_assessments_and_save(identifiers, hierarchy_level, hierarchy_model)

        # Clear cached assessment results to force recalculation
        if 'assessment_results' in st.session_state:
            st.session_state.assessment_results = None

        # Admin debug: Show detailed change information for Excel uploads
        from config import is_current_user_admin
        is_admin = is_current_user_admin()

        if is_admin:
            with st.expander(f"🔧 [ADMIN ONLY] 🔍 Debug: Excel Upload Save Details", expanded=False):
                st.markdown("**Changes Submitted to Change Log:**")

                # Collect all changes for display
                change_details = []
                for identifier in identifiers:
                    # Get current data and pending changes
                    current_data = st.session_state.data_service.get_data(
                        identifier, hierarchy_level, hierarchy_model
                    )
                    pending_changes = change_service.get_pending_changes_for_item(
                        identifier, hierarchy_model
                    )

                    # Filter pending changes to Excel Upload type (most recent)
                    excel_changes = pending_changes[pending_changes['ASSESSMENT_TYPE'] == 'Excel Upload'] if not pending_changes.empty else pd.DataFrame()

                    if not excel_changes.empty:
                        for _, change_row in excel_changes.iterrows():
                            field = change_row['FIELD_UPDATED']
                            old_value = change_row.get('OLD_VALUE', 'NULL')
                            new_value = change_row['NEW_VALUE']

                            change_details.append({
                                'Identifier': identifier,
                                'Field': field,
                                'Old Value (Main Table)': str(old_value) if old_value is not None else 'NULL',
                                'New Value (Pending)': str(new_value),
                                'Timestamp': change_row['CHANGE_TIMESTAMP'],
                                'Assessment Type': change_row['ASSESSMENT_TYPE']
                            })

                if change_details:
                    changes_df = pd.DataFrame(change_details)
                    st.dataframe(changes_df, use_container_width=True, hide_index=True)

                    st.markdown("**Summary:**")
                    st.markdown(f"- **Total changes**: {len(change_details)}")
                    st.markdown(f"- **Identifiers affected**: {len(set([c['Identifier'] for c in change_details]))}")
                    st.markdown(f"- **Unique fields**: {len(set([c['Field'] for c in change_details]))}")
                else:
                    st.info("No changes found in change log")

        # Inform users that submission is complete
        st.success("✅ **Submission Complete!**")
        st.markdown("""
        ### 📋 What Happened:

        ✅ Changes saved to change log with your comment
        ✅ KPI assessments calculated automatically
        ✅ Submitted for validation - ready for approval

        ### Next Steps:

        🎯 **You're all done!** A validator will review and approve your changes.
        """)

    # IMPORTANT: Keep identifiers in session for assessment tab
    # Set this regardless of save mode (validation or direct save)
    hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')

    if hierarchy_model == "Offering Tree (CID)":
        st.session_state.cid_list = identifiers
        st.session_state.current_cid = identifiers[0] if identifiers else ""
    else:
        st.session_state.identifiers_list = identifiers
        st.session_state.current_identifier = identifiers[0] if identifiers else ""
        st.session_state.current_hierarchy = hierarchy_level

    # Mark file as completely processed - do this for both validation and direct save modes
    # This prevents re-reading the Excel file on subsequent page reruns
    if changes_submitted > 0:
        # If changes were submitted for validation, set validation flag
        st.session_state.validation_submitted = True
        st.session_state.file_save_complete = False  # Keep false so validation message shows
    else:
        # If direct save, mark as completed normally
        st.session_state.file_save_complete = True
        
    # Clear the cached Excel data and file uploader if they exist
    if 'cached_excel_data' in st.session_state:
        del st.session_state.cached_excel_data
    if 'excel_uploader' in st.session_state:
        del st.session_state.excel_uploader


def display_save_results(results, progress, status_text):
    """Display save results and provide navigation options"""
    progress.empty()
    status_text.empty()

    # Always show metrics, even if nothing was saved
    total_processed = results['new'] + results['updated'] + results['unchanged'] + results['failed']

    if total_processed > 0:
        # Display metrics
        cols = st.columns(5)
        with cols[0]:
            st.metric("✅ Updated", results['updated'])
        with cols[1]:
            st.metric("🆕 New", results['new'])
        with cols[2]:
            st.metric("🔄 Unchanged", results['unchanged'])
        with cols[3]:
            st.metric("❌ Failed", results['failed'])
        with cols[4]:
            st.metric("📁 Staged", results['staged'])

        # Enhanced feedback messages
        if results['updated'] > 0 or results['new'] > 0:
            st.success(f"✅ Successfully processed {results['updated'] + results['new']} records")
        if results['unchanged'] > 0:
            st.info(f"ℹ️ {results['unchanged']} items had no changes (skipped)")
        if results['failed'] > 0:
            st.error(f"❌ Failed to save {results['failed']} items - please check the logs above")
        if results['staged'] < total_processed:
            st.warning(f"⚠️ Only {results['staged']}/{total_processed} files were saved to stage")
        
        # Clear the file uploader safely
        if 'excel_uploader' in st.session_state:
            del st.session_state['excel_uploader']
        
        # Navigation options
        st.markdown("---")
        st.markdown("### What's next?")
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            if st.button("🎯 Go to Assessment", type="primary", use_container_width=True):
                st.balloons()
                st.session_state.show_assessment_message = True
                st.rerun()

        with col2:
            if st.button("📝 Upload Another File", use_container_width=True):
                st.rerun()
        
        with col3:
            if st.button("👀 View Submitted", use_container_width=True):
                st.session_state.show_validation_message = True
                st.rerun()

    else:
        st.warning("No records were saved")


def render_manual_entry(identifiers_list, hierarchy_level, assessment_mode, hierarchy_model="Product Line (GPID)"):
    """Render manual data entry form"""
    st.markdown("### Manual Data Entry")

    # Initialize session activity tracking
    initialize_session_activity()

    # Show session timeout warning (if approaching timeout)
    render_timeout_warning()

    # Show what will be updated
    display_update_scope(identifiers_list, hierarchy_level, assessment_mode)

    # Initialize current values for single item
    # Only reload if we haven't just completed a save operation OR if identifier changed

    # Create cache key based on identifier + hierarchy
    current_cache_key = f"{identifiers_list[0]}_{hierarchy_level}_{hierarchy_model}"
    previous_cache_key = st.session_state.get('current_values_cache_key', '')

    if st.session_state.get('just_saved_manual_entry', False):
        # Just completed save - don't reload, this prevents resetting form values
        current_values = st.session_state.get('last_current_values', {})
        st.session_state.just_saved_manual_entry = False
    elif current_cache_key == previous_cache_key and 'last_current_values' in st.session_state:
        # Same identifier - use cached data (avoids re-querying on pill clicks)
        current_values = st.session_state.last_current_values
    else:
        # New identifier or first load - query database with loading indicator
        with st.spinner(f"Loading data for {identifiers_list[0]}..."):
            current_values = initialize_current_values(identifiers_list, hierarchy_level, assessment_mode, hierarchy_model)
        st.session_state.last_current_values = current_values
        st.session_state.current_values_cache_key = current_cache_key

    # Initialize active tab in session state
    if 'active_manual_entry_tab' not in st.session_state:
        st.session_state.active_manual_entry_tab = "Essential"

    # Tab selector with pills
    tab_names = [
        "Essential", "Design", "Sourcing", "Waste Landfill",
        "Packaging", "Efficiency", "Lifetime", "Takeback",
        "Recycling", "EcoSolutions"
    ]

    # Use pills for tab selection (preserves state across reruns)
    selected_tab = st.pills(
        "Select Category",
        tab_names,
        selection_mode="single",
        default="Essential",
        key="manual_entry_tab_selector"
    )

    # Update session state when tab changes
    if selected_tab:
        st.session_state.active_manual_entry_tab = selected_tab

    st.markdown("---")

    data = {}

    # Render only the selected tab
    if selected_tab == "Essential":
        data.update(render_essential_tab(current_values))
    elif selected_tab == "Design":
        data.update(render_design_tab(current_values))
    elif selected_tab == "Sourcing":
        data.update(render_sourcing_tab(current_values))
    elif selected_tab == "Waste Landfill":
        data.update(render_waste_landfill_tab(current_values))
    elif selected_tab == "Packaging":
        data.update(render_packaging_tab(current_values))
    elif selected_tab == "Efficiency":
        data.update(render_efficiency_tab(current_values))
    elif selected_tab == "Lifetime":
        data.update(render_lifetime_tab(current_values))
    elif selected_tab == "Takeback":
        data.update(render_takeback_tab(current_values))
    elif selected_tab == "Recycling":
        data.update(render_recycling_tab(current_values))
    elif selected_tab == "EcoSolutions":
        data.update(render_ecosolutions_tab(current_values))

    # Per-tab save button
    st.markdown("---")
    col1, col2 = st.columns([3, 1])

    with col1:
        st.info(f"💡 **Tab Actions:** Save to store your data. Assessment scores update automatically.")

    with col2:
        if st.button(f"💾 Save {selected_tab}", type="primary", key=f"save_{selected_tab}",
                     help="Save this tab's data immediately. Assessment scores are automatically updated after save."):
            save_single_tab_data(data, identifiers_list, hierarchy_level, hierarchy_model, selected_tab)

def display_update_scope(identifiers_list, hierarchy_level, assessment_mode):
    """Display what will be updated (admin only)"""
    from config import SYSTEM_ADMINS
    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    if is_admin:
        # Check if data is cached (no reload needed)
        current_cache_key = f"{identifiers_list[0]}_{hierarchy_level}_{'Product Line (GPID)'}"
        is_cached = st.session_state.get('current_values_cache_key', '') == current_cache_key

        if assessment_mode == "Multiple Items":
            st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Entering data for {len(identifiers_list)} {hierarchy_level}(s)")
            with st.expander("View items to be updated"):
                for item in identifiers_list:
                    st.text(f"• {item}")
        else:
            if is_cached:
                st.info(f"🔧 **[ADMIN ONLY]** 🔍 {identifiers_list[0]} (cached - no reload)")
            else:
                st.info(f"🔧 **[ADMIN ONLY]** 🔍 Loading data for: {identifiers_list[0]} (from database)")


def initialize_current_values(identifiers_list, hierarchy_level, assessment_mode, hierarchy_model="Product Line (GPID)"):
    """Initialize current values for form pre-population

    For Single Item: loads data from that item + pending changes
    For Multiple Items: loads data from first item (for reference/parts lists) + pending changes

    IMPORTANT: Only shows values that were specifically entered at the selected hierarchy level.
    Inherited values from child assessments are NOT shown - those belong in the Aggregated Report.

    Pending changes (from change log) are overlaid on top of saved data
    to show work-in-progress that hasn't been validated yet.
    """
    current_values = {}
    direct_assessment_found = False

    if identifiers_list:
        try:
            identifier = identifiers_list[0]

            # Load saved data from main table
            current_data = st.session_state.data_service.get_data(
                identifier,
                hierarchy_level,
                hierarchy_model
            )

            if not current_data.empty:
                # CRITICAL: Only use values if assessment was done at THIS level
                # Don't show inherited values from child assessments
                if 'IDENTIFIER_LEVEL' in current_data.columns:
                    # Filter to find records where assessment was done at this level
                    direct_records = current_data[current_data['IDENTIFIER_LEVEL'] == hierarchy_level]

                    if not direct_records.empty:
                        current_values = direct_records.iloc[0].to_dict()
                        direct_assessment_found = True
                    # If no direct assessment at this level, leave current_values empty
                    # User will see blank form and can enter new assessment
                else:
                    # Fallback for data without IDENTIFIER_LEVEL column
                    current_values = current_data.iloc[0].to_dict()
                    direct_assessment_found = True

            # Also load pending changes from change log and overlay them
            # This shows work-in-progress data that hasn't been validated yet
            if 'change_log_service' not in st.session_state:
                from SERVICES.change_log_service import ChangeLogService
                from snowflake.snowpark.context import get_active_session
                session = get_active_session()
                st.session_state.change_log_service = ChangeLogService(session)

            pending_changes = st.session_state.change_log_service.get_pending_changes_for_item(
                identifier, hierarchy_model
            )

            pending_count = 0
            if not pending_changes.empty:
                # Overlay pending changes on top of saved data
                # IMPORTANT: pending_changes is ordered by CHANGE_TIMESTAMP DESC (newest first)
                # For each field, only use the MOST RECENT pending change (first occurrence)
                processed_fields = set()
                for _, change in pending_changes.iterrows():
                    field = change['FIELD_UPDATED']

                    # Skip if we've already processed this field (keep only the most recent)
                    if field in processed_fields:
                        continue

                    new_value = change['NEW_VALUE']
                    current_values[field] = new_value
                    processed_fields.add(field)
                    pending_count += 1

            # Show appropriate message
            from config import is_current_user_admin
            is_admin = is_current_user_admin()

            # Check if child assessments exist (data exists but not at this level)
            has_child_assessments = not current_data.empty and not direct_assessment_found

            if assessment_mode == "Single Item":
                if is_admin and pending_count > 0:
                    st.warning(f"🔧 **[ADMIN ONLY]** ⚠️ {pending_count} pending change(s) awaiting validation")

                # Show user-facing WARNING when child assessments exist but no direct assessment
                if has_child_assessments and pending_count == 0:
                    # Get unique child levels where assessments were done
                    child_levels = current_data['IDENTIFIER_LEVEL'].dropna().unique().tolist() if 'IDENTIFIER_LEVEL' in current_data.columns else []
                    child_count = len(current_data)
                    if child_levels:
                        st.warning(
                            f"**Child assessments already exist for this identifier.**\n\n"
                            f"- **{child_count} records** found at: {', '.join(child_levels)}\n"
                            f"- No direct assessment exists at **{hierarchy_level}** level\n\n"
                            f"If you enter data here, it will create a new assessment at {hierarchy_level} level. "
                            f"This may cause confusion as child-level data already exists.\n\n"
                            f"**Recommendation:** View the **Aggregated Report** to see existing child data before proceeding."
                        )

                if is_admin:
                    if direct_assessment_found and pending_count > 0:
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Loaded direct assessment + {pending_count} pending changes")
                    elif direct_assessment_found:
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Loaded direct assessment at {hierarchy_level} level")
                    elif has_child_assessments:
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: {len(current_data)} child records found, but none at {hierarchy_level} level - blank form")
                    elif pending_count > 0:
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: No saved data - showing pending changes only")
                    else:
                        st.info("🔧 **[ADMIN ONLY]** 🔍 DEBUG: No existing data - blank form")
            else:
                if is_admin:
                    if pending_count > 0:
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Reference data from {identifier} ({pending_count} pending changes)")
                    else:
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Reference data from {identifier}")

        except Exception as e:
            st.error(f"❌ Error loading data: {str(e)}")

    return current_values


def render_save_section(data, identifiers_list, hierarchy_level, hierarchy_model="Product Line (GPID)"):
    """Render save buttons and validation section"""
    st.divider()

    # Clean and validate data for saving using proper type conversion
    # First remove empty values
    filtered_data = {k: v for k, v in data.items()
                     if v not in ["Not Set", "", None]}

    # Then apply proper type conversion and cleaning
    clean_data = clean_kpi_data_for_save(filtered_data)

    # Validate data before allowing save
    sanitized_data, validation_errors, auto_fixes = InputValidator.sanitize_dict(
        clean_data,
        comment_fields=['User_Comment', 'COMMENT'],
        skip_validation_fields=['recyclability_details', 'packaging_details', 'Lifetime_ExtensionServices_Details'],
        numeric_fields=[
            'Existing_Product_Weight', 'Redesigned_Product_Weight',
            'Product_Total_Weight', 'Packaging_Total_Weight',
            'Product_Sustainable_Material_Mechanical_Recycled',
            'Product_Sustainable_Material_Chemical_Recycled', 'Product_Sustainable_Material_Renewable',
            'Product_Sustainable_Material_Low_Carbon', 'Product_Sustainable_Material_Others',
            'Product_Sustainable_Material_Weight', 'Packaging_Sustainable_Material_Mechanical_Recycled',
            'Packaging_Sustainable_Material_Chemical_Recycled', 'Packaging_Sustainable_Material_Renewable',
            'Packaging_Sustainable_Material_Low_Carbon', 'Packaging_Sustainable_Material_Others',
            'Reference_Product_Packaging_Weight', 'Market_Entry_Year',
            'Product_Efficiency_Threshold', 'Product_Efficiency_Rate',
            'Product_Takeback_Threshold', 'Product_Takeback_Rate',
            'Product_Recycling_Threshold', 'Product_Recycling_Rate'
        ]
    )

    # Show auto-fixes to user (not blocking, just informational)
    if auto_fixes:
        st.info(f"**Auto-corrected {len(auto_fixes)} field(s):** " + ", ".join(auto_fixes))

    # Show validation errors if any
    if validation_errors:
        st.error("⚠️ **Validation Issues Detected:**")
        for error in validation_errors:
            st.error(f"  • {error}")
        st.warning("Please correct the issues above before saving.")

    col1, col2, col3, col4 = st.columns([1, 1, 1, 1])

    with col1:
        if st.button("✅ Validate", type="secondary",
                    help="Validates your data against business rules and checks for common errors. This does NOT save your data - use this to check quality before saving."):
            validate_data(data)

    with col2:
        if st.button("👁️ Preview Changes", type="secondary",
                    help="Shows exactly what fields will be changed in the database before you save. Use this to verify your changes look correct before committing them."):
            preview_changes(identifiers_list, hierarchy_level, data)

    with col3:
        # Delta mode: Always enabled for normal users, optional for admins
        current_user = st.session_state.get('username', '').lower()
        if 'data_service' in st.session_state:
            admins = get_system_admins_from_db(st.session_state.data_service.session)
        else:
            admins = [a.lower() for a in SYSTEM_ADMINS]
        is_admin = current_user in admins

        if is_admin:
            use_delta = st.checkbox("🔧 [ADMIN ONLY] Delta Mode", value=True,
                                   help="Delta mode only saves fields that changed (recommended). Uncheck to overwrite ALL fields including empty ones - use with extreme caution as this can erase existing data.")
        else:
            use_delta = True
            st.caption("✓ Delta mode enabled", help="Only changed fields will be saved - existing data is preserved.")

    with col4:
        # Disable save button if validation errors exist
        save_disabled = len(validation_errors) > 0
        if st.button("💾 Save Data (Assessment Required)", type="primary", disabled=save_disabled,
                    help="Saves your data to the database. After saving, you MUST run the KPI assessment (use sidebar to select identifier and click 'Show Assessment') to calculate scores, then submit for validation before data becomes final." if not save_disabled
                    else "Cannot save - please fix the validation errors shown above before proceeding."):
            save_manual_data(identifiers_list, hierarchy_level, sanitized_data, use_delta, hierarchy_model)


def save_single_tab_data(data, identifiers_list, hierarchy_level, hierarchy_model, tab_name):
    """Save data from a single tab via change log (4-eye validation)"""
    # VERSION CHECK: Confirm save_single_tab_data is called (commit f979a55)
    st.info(f"🔧 **[VERSION CHECK]** save_single_tab_data called - tab: {tab_name}, identifiers: {len(identifiers_list)}")

    try:
        # Reset debug flag to allow showing debug info for this save
        st.session_state.debug_shown_for_save = False

        # Update activity to prevent session timeout
        update_activity()

        # **SECURITY: Check RLS permissions before allowing save**
        has_permission, blocked_ids = validate_rls_permissions(
            identifiers_list, hierarchy_level, hierarchy_model
        )

        if blocked_ids:
            st.error(f"""
            ❌ **Access Denied**: You don't have permission to modify the following identifiers:

            {', '.join(blocked_ids)}

            **Reason**: These identifiers belong to divisions outside your access scope.

            Please contact your administrator if you believe you should have access.
            """)
            return

        if not has_permission:
            st.error("❌ Permission check failed. Cannot save data.")
            return

        # Clean and validate data
        # Admin debug: Check what's in the original data dict
        from config import is_current_user_admin
        is_admin = is_current_user_admin()

        if is_admin and tab_name == "Waste Landfill":
            with st.expander("🔧 [ADMIN ONLY] DEBUG: Waste Landfill Save Processing", expanded=True):
                st.write("**Step 1: Original data dict from render function:**")
                st.write(f"  - Keys in data: {list(data.keys())}")
                if 'Site_Location' in data:
                    st.success(f"  ✅ Site_Location in data: {data['Site_Location']}")
                else:
                    st.error(f"  ❌ Site_Location NOT in data dict!")
                if 'Waste_Sites_Details' in data:
                    st.info(f"  - Waste_Sites_Details length: {len(data.get('Waste_Sites_Details', ''))}")

        # Fields that support explicit clearing (None means "delete this value")
        # These are optional fields where unchecking a checkbox should clear the database value
        clearable_fields = {
            'Existing_Product_Weight', 'Redesigned_Product_Weight',
            'Design_Resource_Reduction_Rate', 'Circular Design Principles Resource Reduction Threshold',
            'Lifetime_Document_ID', 'Ecodesign_Document_ID'
        }

        # Fields where empty string means "clear this value" (explicit clearing via "Not set" selection)
        # These fields need to support users clearing previously set values
        clearable_fields_allow_empty = {
            'Waste_Treatment_Method', 'Site_Location', 'Site_Type'
        }

        # Filter out empty values, but keep None for clearable fields (explicit clearing)
        filtered_data = {}
        for k, v in data.items():
            if v == "Not Set":
                continue  # Always skip "Not Set" (should be converted to '' by now)
            if v == "":
                # Allow empty string for waste treatment fields (means "clear this value")
                if k in clearable_fields_allow_empty:
                    filtered_data[k] = v
                else:
                    continue  # Skip empty strings for other fields
            elif v is None:
                # Only keep None if it's a clearable field (means user wants to clear it)
                if k in clearable_fields:
                    filtered_data[k] = v
                # Otherwise skip (None means field not filled in)
            else:
                # Keep all non-empty values
                filtered_data[k] = v

        # Admin debug: Check if fields survived filtering
        if is_admin and tab_name == "Waste Landfill":
            with st.expander("🔧 [ADMIN ONLY] DEBUG: After Filtering", expanded=True):
                st.write("**Step 2: After filtering (removing 'Not Set', '', None):**")
                st.write(f"  - Keys in filtered_data: {list(filtered_data.keys())}")
                if 'Site_Location' in filtered_data:
                    st.success(f"  ✅ Site_Location in filtered_data: {filtered_data['Site_Location']}")
                else:
                    st.error(f"  ❌ Site_Location was FILTERED OUT!")
                    if 'Site_Location' in data:
                        st.write(f"  - Original value was: {repr(data['Site_Location'])}")

        if is_admin and 'recyclability_details' in data:
            if 'recyclability_details' in filtered_data:
                st.success(f"🔧 [ADMIN ONLY] DEBUG save_single_tab_data: recyclability_details in filtered_data (length: {len(filtered_data.get('recyclability_details', ''))})")
            else:
                st.error(f"🔧 [ADMIN ONLY] DEBUG save_single_tab_data: recyclability_details was FILTERED OUT! Original value: {data.get('recyclability_details', 'MISSING')[:100]}")

        clean_data = clean_kpi_data_for_save(filtered_data)

        # Admin debug: Check if fields survived cleaning
        if is_admin and tab_name == "Waste Landfill":
            with st.expander("🔧 [ADMIN ONLY] DEBUG: After Cleaning", expanded=True):
                st.write("**Step 3: After clean_kpi_data_for_save:**")
                st.write(f"  - Keys in clean_data: {list(clean_data.keys())}")
                if 'Site_Location' in clean_data:
                    st.success(f"  ✅ Site_Location in clean_data: {clean_data['Site_Location']}")
                else:
                    st.error(f"  ❌ Site_Location was REMOVED by clean_kpi_data_for_save!")

        if is_admin and 'recyclability_details' in filtered_data:
            if 'recyclability_details' in clean_data:
                st.success(f"🔧 [ADMIN ONLY] DEBUG: recyclability_details in clean_data (length: {len(clean_data.get('recyclability_details', ''))})")
            else:
                st.error(f"🔧 [ADMIN ONLY] DEBUG: recyclability_details was REMOVED by clean_kpi_data_for_save!")

        # Sanitize for SQL injection protection
        # IMPORTANT: Skip validation for JSON fields and free-text location fields
        # Site_Location can contain special chars (hyphens, semicolons, location names)
        sanitized_data, validation_errors, auto_fixes = InputValidator.sanitize_dict(
            clean_data,
            skip_validation_fields=['recyclability_details', 'packaging_details', 'Waste_Sites_Details', 'Lifetime_ExtensionServices_Details', 'Site_Location']
        )

        # Show auto-fixes to user (not blocking, just informational)
        if auto_fixes:
            st.info(f"**Auto-corrected {len(auto_fixes)} field(s):** " + ", ".join(auto_fixes))

        # Admin debug: Check if fields survived sanitization
        if is_admin and tab_name == "Waste Landfill":
            with st.expander("🔧 [ADMIN ONLY] DEBUG: After Sanitization", expanded=True):
                st.write("**Step 4: After InputValidator.sanitize_dict:**")
                st.write(f"  - Keys in sanitized_data: {list(sanitized_data.keys())}")
                if 'Site_Location' in sanitized_data:
                    st.success(f"  ✅ Site_Location in sanitized_data: {sanitized_data['Site_Location']}")
                else:
                    st.error(f"  ❌ Site_Location was REMOVED by InputValidator.sanitize_dict!")
                if validation_errors:
                    st.warning(f"  - Validation errors: {validation_errors}")

        if is_admin and 'recyclability_details' in clean_data:
            if 'recyclability_details' in sanitized_data:
                st.success(f"🔧 [ADMIN ONLY] DEBUG: recyclability_details in sanitized_data (length: {len(sanitized_data.get('recyclability_details', ''))})")
            else:
                st.error(f"🔧 [ADMIN ONLY] DEBUG: recyclability_details was REMOVED by InputValidator.sanitize_dict!")

        # Initialize change log service if needed
        if 'change_log_service' not in st.session_state:
            from SERVICES.change_log_service import ChangeLogService
            from snowflake.snowpark.context import get_active_session
            session = get_active_session()
            st.session_state.change_log_service = ChangeLogService(session)

        change_log_service = st.session_state.change_log_service
        changes_submitted = 0

        # Create change records for each identifier (4-eye principle)
        for identifier in identifiers_list:
            # Get current validated data from main table
            current_data = st.session_state.data_service.get_data(
                identifier, hierarchy_level, hierarchy_model
            )

            # Get pending changes to check for conflicts
            pending_changes = change_log_service.get_pending_changes_for_item(
                identifier, hierarchy_model
            )

            # Log each field as a change
            for field, new_value in sanitized_data.items():
                # Get the validated value from main table
                old_value = None
                if not current_data.empty and field in current_data.columns:
                    old_value = current_data.iloc[0][field] if not pd.isna(current_data.iloc[0][field]) else None

                # Admin debug for recyclability_details specifically
                if is_admin and field == 'recyclability_details':
                    st.warning(f"🔧 [ADMIN ONLY] DEBUG: Processing recyclability_details")
                    st.write(f"  - Old value: {str(old_value)[:100] if old_value else 'None'}")
                    st.write(f"  - New value: {str(new_value)[:100]}")
                    st.write(f"  - current_data.empty: {current_data.empty}")
                    st.write(f"  - old_value != new_value: {old_value != new_value}")

                # Check if there's already a pending change for this field
                existing_pending = pending_changes[pending_changes['FIELD_UPDATED'] == field] if not pending_changes.empty else pd.DataFrame()

                if not existing_pending.empty:
                    # There's already a pending change - replace it
                    existing_value = existing_pending.iloc[0]['NEW_VALUE']

                    # Normalize values for comparison (handle JSON encoding from database)
                    def normalize_value(val, field_name=None):
                        """Normalize value for comparison by handling JSON encoding and abbreviated forms"""
                        if val is None:
                            return None
                        # Convert to string
                        val_str = str(val)
                        # Try to parse as JSON if it looks like JSON
                        if val_str.startswith('"') and val_str.endswith('"'):
                            try:
                                import json
                                val_str = json.loads(val_str)
                            except:
                                pass

                        # Normalize abbreviated waste method values to full description
                        if field_name == 'Waste_Treatment_Method':
                            waste_abbreviation_map = {
                                'NoNoHaWaSeLa': 'No non-hazardous waste is sent to a landfill',
                                'NoHaWaSeLaAlDiMeEx': 'Non-hazardous waste is sent to a landfill, where there is no alternative option available within 100km of a facility'
                            }
                            val_str = waste_abbreviation_map.get(val_str, val_str)

                        return val_str

                    existing_value_normalized = normalize_value(existing_value, field)
                    new_value_normalized = normalize_value(new_value, field)

                    # Debug for Site_Location and recyclability_details
                    if is_admin and field in ['recyclability_details', 'Site_Location']:
                        st.info(f"🔧 [ADMIN ONLY] DEBUG: Found existing pending change for {field}")
                        st.write(f"  - Existing pending value type: {type(existing_value).__name__}")
                        st.write(f"  - Existing pending value: {str(existing_value)[:200]}")
                        st.write(f"  - Existing NORMALIZED: {str(existing_value_normalized)[:200]}")
                        st.write(f"  - New value type: {type(new_value).__name__}")
                        st.write(f"  - New value: {str(new_value)[:200]}")
                        st.write(f"  - New NORMALIZED: {str(new_value_normalized)[:200]}")
                        st.write(f"  - Are they equal (raw)? {existing_value == new_value}")
                        st.write(f"  - Are they equal (normalized)? {existing_value_normalized == new_value_normalized}")
                        st.write(f"  - Will replace: {existing_value_normalized != new_value_normalized}")

                    # Only replace if the new value is different from the pending value (use normalized values)
                    if existing_value_normalized != new_value_normalized:
                        # Delete the old pending change
                        old_change_id = existing_pending.iloc[0]['CHANGE_ID']

                        if is_admin and field in ['recyclability_details', 'Site_Location']:
                            st.info(f"🔧 [ADMIN ONLY] DEBUG: Deleting old pending change {old_change_id} for {field}")

                        change_log_service.delete_pending_change(old_change_id)

                        if is_admin and field in ['recyclability_details', 'Site_Location']:
                            st.success(f"🔧 [ADMIN ONLY] DEBUG: Deleted change {old_change_id}")

                        # Create new change record
                        if is_admin and field in ['recyclability_details', 'Site_Location']:
                            st.info(f"🔧 [ADMIN ONLY] DEBUG: Creating new change for {field}")
                            st.write(f"  - Old value: {str(old_value)[:100]}")
                            st.write(f"  - New value: {str(new_value)[:100]}")

                        change_id = change_log_service.add_change_to_log(
                            hierarchy_model=hierarchy_model,
                            hierarchy_level=hierarchy_level,
                            identifier=identifier,
                            field_updated=field,
                            old_value=old_value,
                            new_value=new_value,
                            user_comment=f"Manual entry: {tab_name} tab (replaced pending change)",
                            assessment_type="Manual Entry"
                        )

                        if is_admin and field in ['recyclability_details', 'Site_Location']:
                            st.write(f"🔧 [ADMIN ONLY] DEBUG: add_change_to_log returned: {change_id}")

                        if change_id:
                            changes_submitted += 1
                            if is_admin and field in ['recyclability_details', 'Site_Location']:
                                st.success(f"🔧 [ADMIN ONLY] DEBUG: Successfully replaced {field} change (new ID: {change_id})")
                        else:
                            if is_admin and field in ['recyclability_details', 'Site_Location']:
                                st.error(f"🔧 [ADMIN ONLY] DEBUG: Failed to create new change for {field}! add_change_to_log returned {change_id}")
                    else:
                        if is_admin and field in ['recyclability_details', 'Site_Location']:
                            st.info(f"🔧 [ADMIN ONLY] DEBUG: Skipped {field} (existing pending value same as new value after normalization)")
                else:
                    # No pending change - only log if there's actually a change from validated value
                    if current_data.empty or old_value != new_value:
                        if is_admin and field == 'recyclability_details':
                            st.info(f"🔧 [ADMIN ONLY] DEBUG: Creating NEW change for recyclability_details")

                        change_id = change_log_service.add_change_to_log(
                            hierarchy_model=hierarchy_model,
                            hierarchy_level=hierarchy_level,
                            identifier=identifier,
                            field_updated=field,
                            old_value=old_value,
                            new_value=new_value,
                            user_comment=f"Manual entry: {tab_name} tab",
                            assessment_type="Manual Entry"
                        )
                        if change_id:
                            changes_submitted += 1
                            if is_admin and field == 'recyclability_details':
                                st.success(f"🔧 [ADMIN ONLY] DEBUG: Successfully created recyclability_details change (ID: {change_id})")
                        else:
                            if is_admin and field == 'recyclability_details':
                                st.error(f"🔧 [ADMIN ONLY] DEBUG: Failed to create recyclability_details change!")
                    else:
                        if is_admin and field == 'recyclability_details':
                            st.warning(f"🔧 [ADMIN ONLY] DEBUG: Skipped recyclability_details (old value same as new value)")

        # Auto-run assessment after creating change records
        if is_admin:
            st.success(f"✅ **[CHECKPOINT 1]** About to call auto_run_assessments_and_save for {len(identifiers_list)} identifiers")
        auto_run_assessments_and_save(identifiers_list, hierarchy_level, hierarchy_model)
        if is_admin:
            st.success(f"✅ **[CHECKPOINT 2]** Returned from auto_run_assessments_and_save")

        # Clear cached assessment results to force recalculation
        if 'assessment_results' in st.session_state:
            st.session_state.assessment_results = None

        # Set flag to prevent reloading current_values on next rerun
        st.session_state.just_saved_manual_entry = True

        # Show success message with validation info
        if changes_submitted > 0:
            st.success(f"✅ {tab_name} saved - {changes_submitted} change(s) pending validation")

            # ADMIN DEBUG: Enhanced tracking for manual entries
            username_user = st.session_state.get('username', '').lower()
            if 'data_service' in st.session_state:
                admins_user = get_system_admins_from_db(st.session_state.data_service.session)
            else:
                from config import SYSTEM_ADMINS
                admins_user = [admin.lower() for admin in SYSTEM_ADMINS]
            is_admin_user = username_user in admins_user

            if is_admin_user:
                # Check if this is a manual entry
                identifier_source = st.session_state.get('gpid_identifier_source') or st.session_state.get('cid_identifier_source')

                if identifier_source == 'MANUAL_ENTRY':
                    with st.expander("🔧 [ADMIN ONLY] Manual Entry Save Debug", expanded=True):
                        st.write("### Manual Entry Save Tracking")

                        for identifier in identifiers_list:
                            st.write(f"**Identifier: {identifier}**")

                            # Map hierarchy level to column
                            if hierarchy_model == 'Product Line (GPID)':
                                level_map = {
                                    'GP ID': '"GP ID"',
                                    'Product Line 1': '"Product Line 1 Code"',
                                    'Product Line 2': '"Product Line 2 Code"',
                                    'Product Line 3': '"Product Line 3 Code"',
                                    'Product Group': '"Product Group"'
                                }
                                id_col = level_map.get(hierarchy_level, '"GP ID"')
                            else:
                                id_col = '"CID"'

                            # Check skeleton record
                            skeleton_query = f"""
                            SELECT
                                {id_col} as IDENTIFIER,
                                TEMP_DIVISION,
                                "Division",
                                IDENTIFIER_SOURCE,
                                FLAG_REVIEW_NEEDED,
                                ASSESSMENT_STATUS,
                                ASSESSMENT_DATE
                            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                            WHERE {id_col} = ?
                            """

                            try:
                                skeleton = st.session_state.data_service.session.sql(
                                    skeleton_query, [identifier]
                                ).to_pandas()

                                if not skeleton.empty:
                                    st.success(f"✅ Skeleton record exists")
                                    st.dataframe(skeleton, use_container_width=True)

                                    row = skeleton.iloc[0]
                                    # Handle column name variations (pandas may change case)
                                    div_col = 'Division' if 'Division' in skeleton.columns else 'DIVISION'

                                    if row.get('TEMP_DIVISION') and row.get(div_col):
                                        st.success(f"✅ Both TEMP_DIVISION and Division are set")
                                    else:
                                        st.error(f"❌ Missing division fields!")
                                        st.write(f"TEMP_DIVISION: {row.get('TEMP_DIVISION')}")
                                        st.write(f"Division: {row.get(div_col)}")
                                else:
                                    st.error(f"❌ NO skeleton record found!")
                                    st.warning("This will cause 'Division: Unknown' in validation tab")

                            except Exception as e:
                                st.error(f"Error checking skeleton: {str(e)}")

                            # Show recent changelog entries
                            changelog_query = """
                            SELECT
                                CHANGE_ID,
                                FIELD_UPDATED,
                                OLD_VALUE,
                                NEW_VALUE,
                                ASSESSMENT_TYPE,
                                CHANGE_TIMESTAMP
                            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
                            WHERE IDENTIFIER = ?
                              AND HIERARCHY_MODEL = ?
                            ORDER BY CHANGE_TIMESTAMP DESC
                            LIMIT 10
                            """

                            try:
                                changelog = st.session_state.data_service.session.sql(
                                    changelog_query, [identifier, hierarchy_model]
                                ).to_pandas()

                                if not changelog.empty:
                                    st.write(f"**Recent changelog entries ({len(changelog)}):**")
                                    st.dataframe(changelog, use_container_width=True)

                                    manual_count = len(changelog[changelog['ASSESSMENT_TYPE'] == 'Manual Entry'])
                                    auto_count = len(changelog[changelog['ASSESSMENT_TYPE'] == 'Auto Assessment'])

                                    st.write(f"- Manual Entry changes: {manual_count}")
                                    st.write(f"- Auto Assessment changes: {auto_count}")
                                else:
                                    st.warning("No changelog entries found")

                            except Exception as e:
                                st.error(f"Error checking changelog: {str(e)}")

                            st.write("---")
        else:
            st.info("ℹ️ No changes detected")

        # Admin debug: Show detailed change information
        from config import is_current_user_admin
        is_admin = is_current_user_admin()

        if is_admin and changes_submitted > 0:
            with st.expander(f"🔧 [ADMIN ONLY] 🔍 Debug: {tab_name} Save Details", expanded=False):
                st.markdown("**Changes Submitted to Change Log:**")

                # Collect all changes for display
                change_details = []
                for identifier in identifiers_list:
                    # Get current data and pending changes
                    current_data = st.session_state.data_service.get_data(
                        identifier, hierarchy_level, hierarchy_model
                    )
                    pending_changes = change_log_service.get_pending_changes_for_item(
                        identifier, hierarchy_model
                    )

                    # Filter pending changes to only those from this save (most recent for each field in sanitized_data)
                    for field, new_value in sanitized_data.items():
                        old_value = None
                        if not current_data.empty and field in current_data.columns:
                            old_value = current_data.iloc[0][field] if not pd.isna(current_data.iloc[0][field]) else None

                        # Check if this field has a pending change
                        field_pending = pending_changes[pending_changes['FIELD_UPDATED'] == field] if not pending_changes.empty else pd.DataFrame()

                        if not field_pending.empty:
                            latest_change = field_pending.iloc[0]
                            change_details.append({
                                'Identifier': identifier,
                                'Field': field,
                                'Old Value (Main Table)': str(old_value) if old_value is not None else 'NULL',
                                'New Value (Pending)': str(latest_change['NEW_VALUE']),
                                'Action': 'Replaced' if len(field_pending) > 1 else 'Created',
                                'Timestamp': latest_change['CHANGE_TIMESTAMP'],
                                'Assessment Type': latest_change['ASSESSMENT_TYPE']
                            })

                if change_details:
                    changes_df = pd.DataFrame(change_details)
                    st.dataframe(changes_df, use_container_width=True, hide_index=True)

                    st.markdown("**Legend:**")
                    st.markdown("- **Old Value**: The validated value currently in the main table")
                    st.markdown("- **New Value**: The pending value awaiting validation in the change log")
                    st.markdown("- **Action**: Whether this created a new pending change or replaced an existing one")
                else:
                    st.info("No field-level changes detected (possibly only KPI score updates)")

        # Update activity again after successful save
        update_activity()

    except Exception as e:
        st.error(f"❌ Error saving {tab_name} data: {str(e)}")
        logger.error(f"Failed to save tab data: {tab_name}", exc_info=True)


def auto_run_assessments_and_save(identifiers, hierarchy_level, hierarchy_model, cid_tree_level_map=None):
    """Auto-run assessments for saved identifiers and save results to main table (silent)

    This function handles both cases:
    1. Data already in main table (manual entry flow)
    2. Data only in change log (Excel upload flow before validation)

    PERFORMANCE OPTIMIZATION: For batch Excel uploads, calculates assessment ONCE
    and applies same KPI scores to all identifiers in a single batch insert.

    Args:
        cid_tree_level_map: Optional dict mapping CID identifiers to their individual tree levels.
                           Used when hierarchy_level is 'MIXED_CID_LEVELS' (from PL code expansion).
    """
    # Handle MIXED_CID_LEVELS from PL code expansion
    is_mixed_cid_levels = (hierarchy_level == 'MIXED_CID_LEVELS')
    if cid_tree_level_map is None:
        cid_tree_level_map = {}
    from config import SYSTEM_ADMINS
    from config import is_current_user_admin
    is_admin = is_current_user_admin()
    auto_collapse = st.session_state.get('hide_upload_details', False)

    # VERSION CHECK: This message confirms new debug code is loaded (commit ac0d373)
    st.info(f"🔧 **[VERSION CHECK]** _save_all_items_to_changelog function loaded - commit ac0d373 - {len(identifiers)} identifiers")

    # Collect debug info for batch display (admin only)
    batch_kpi_results = {}  # {identifier: kpi_scores}
    is_batch = len(identifiers) > 1

    try:
        assessment_count = 0

        # PERFORMANCE OPTIMIZATION: Check if this is a batch Excel upload
        # All identifiers from same Excel have identical field data → identical KPI scores
        # We can calculate once and batch insert instead of 69 calculations + 690 inserts
        is_batch_excel_upload = False
        if is_batch:
            # Check if all identifiers have pending changes from "Excel Upload"
            first_identifier_changes = st.session_state.change_log_service.get_pending_changes_for_item(
                identifiers[0], hierarchy_model
            )
            if not first_identifier_changes.empty:
                field_changes = first_identifier_changes[first_identifier_changes['ASSESSMENT_TYPE'] != 'Auto Assessment']
                excel_upload_changes = field_changes[field_changes['ASSESSMENT_TYPE'] == 'Excel Upload']

                # If first identifier has Excel Upload changes, assume all do (batch upload)
                if not excel_upload_changes.empty:
                    is_batch_excel_upload = True
                    if is_admin:
                        st.info(f"🔧 **[ADMIN ONLY]** ⚡ **BATCH OPTIMIZATION ACTIVE**: All {len(identifiers)} items from same Excel → Calculate once, insert in batch")

        # For batch processing, show a single info message
        if is_admin and is_batch and not is_batch_excel_upload:
            st.info(f"🔧 **[ADMIN ONLY]** 🔄 Processing {len(identifiers)} items in batch mode (showing details for first item only)")

        # BATCH EXCEL UPLOAD OPTIMIZATION: Calculate once, insert in batch
        if is_batch_excel_upload:
            # Step 1: Calculate assessment ONCE using first identifier's data
            first_identifier = identifiers[0]

            # Get pending changes for first identifier
            pending_changes = st.session_state.change_log_service.get_pending_changes_for_item(
                first_identifier, hierarchy_model
            )
            field_changes = pending_changes[pending_changes['ASSESSMENT_TYPE'] != 'Auto Assessment']

            # Reconstruct data with baseline + pending changes
            baseline_data = st.session_state.data_service.get_data(first_identifier, hierarchy_level, hierarchy_model)
            if not baseline_data.empty:
                reconstructed_data = baseline_data.iloc[0].to_dict()
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** 📊 Using baseline data from main table, overlaying {len(field_changes)} pending changes")
            else:
                reconstructed_data = {}
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** 📊 No baseline data, using only pending changes")

            # Overlay pending changes
            from utils import overlay_pending_changes
            reconstructed_data = overlay_pending_changes(reconstructed_data, field_changes)
            data = pd.DataFrame([reconstructed_data])

            # Check if there are any Manual Entry changes to input fields (not KPI fields)
            has_manual_entry_changes = False
            if not field_changes.empty:
                manual_entry_changes = field_changes[
                    (field_changes['ASSESSMENT_TYPE'] == 'Manual Entry') &
                    (~field_changes['FIELD_UPDATED'].str.startswith('KPI'))
                ]
                has_manual_entry_changes = not manual_entry_changes.empty

            # Check for Excel-extracted KPI scores
            excel_extracted_kpis = {}
            if not field_changes.empty:
                excel_kpi_changes = field_changes[
                    (field_changes['FIELD_UPDATED'].str.startswith('KPI')) &
                    (field_changes['ASSESSMENT_TYPE'] == 'Excel Upload')
                ]
                for _, row in excel_kpi_changes.iterrows():
                    kpi_field = row['FIELD_UPDATED']
                    kpi_value = row['NEW_VALUE']
                    try:
                        if isinstance(kpi_value, str):
                            kpi_value = json.loads(kpi_value) if kpi_value else 0
                        excel_extracted_kpis[kpi_field] = int(kpi_value)
                    except (json.JSONDecodeError, ValueError, TypeError) as e:
                        logger.warning(f"Failed to parse KPI value for {kpi_field}: {kpi_value}", exception=e)
                        excel_extracted_kpis[kpi_field] = 0

            # Calculate assessment ONCE
            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** ⚡ Calculating KPI scores once for all {len(identifiers)} items...")

            results = st.session_state.assessment_service.calculate_assessment(data, hierarchy_level)
            kpi_scores = results.get('kpi_data', {})

            # Override with Excel-extracted KPIs ONLY if no Manual Entry changes exist
            # If Manual Entry changes exist, use recalculated KPIs (don't preserve Excel values)
            if excel_extracted_kpis and not has_manual_entry_changes:
                logger.info(f"Preserving {len(excel_extracted_kpis)} KPI scores extracted from Excel (no manual changes)")
                kpi_scores.update(excel_extracted_kpis)
            elif excel_extracted_kpis and has_manual_entry_changes:
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** ⚡ Manual Entry changes detected - using recalculated KPIs instead of Excel values")

            # Recalculate summary fields (always, whether using Excel KPIs or recalculated)
            kpi_fields = ['KPI1_Design', 'KPI2_Sourcing', 'KPI3_Wastetolandfill', 'KPI4_PackagingandLogistics',
                         'KPI5_Efficiency', 'KPI6_Lifetime', 'KPI7_Takeback', 'KPI8_Recycling']
            kpis_fulfilled = sum(1 for kpi in kpi_fields if kpi_scores.get(kpi, 0) == 1)
            kpi_ratio = kpis_fulfilled / 8.0
            kpi_scores['KPIs_fulfilled'] = kpis_fulfilled
            kpi_scores['KPI_Ratio'] = kpi_ratio

            if not kpi_scores:
                logger.warning(f"No KPI scores extracted - skipping batch save")
                if is_admin:
                    st.error(f"🔧 **[ADMIN ONLY]** ⚠️ No KPI scores extracted - skipping database save")
                return  # Exit early

            # Step 2: Create changelog entries for ALL identifiers in a list
            all_kpi_changes = []

            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** ⚡ Creating {len(identifiers)} × {len(kpi_scores)} = {len(identifiers) * len(kpi_scores)} changelog entries...")

            # OPTIMIZATION: Batch fetch all data instead of individual queries (79 queries → 3 queries)
            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** ⚡ BATCH OPTIMIZATION: Fetching data for all {len(identifiers)} identifiers in 3 queries (was {len(identifiers) * 3} queries)")

            # Batch fetch 1: Get all current validated data in one query
            all_current_data = {}
            if identifiers:
                batch_data = st.session_state.data_service.get_data_batch(identifiers, hierarchy_level, hierarchy_model)
                if not batch_data.empty:
                    # Convert to dict keyed by identifier for fast lookup
                    if hierarchy_model == "Offering Tree (CID)":
                        id_col = "CID"
                    else:
                        # Get GPID column name for this level
                        gpid_hierarchy_map = {
                            "Product Group": "Product Group",
                            "Product Line 1": "Product Line 1 Code",
                            "Product Line 2": "Product Line 2 Code",
                            "Product Line 3": "Product Line 3 Code",
                            "GP ID": "GP ID"
                        }
                        id_col = gpid_hierarchy_map.get(hierarchy_level, "GP ID")

                    for _, row in batch_data.iterrows():
                        identifier_value = row[id_col]
                        all_current_data[identifier_value] = row.to_dict()

            # Batch fetch 2: Get all pending changes in one query
            all_pending_changes = {}
            if identifiers:
                pending_query = f"""
                SELECT *
                FROM {st.session_state.change_log_service.change_log_table}
                WHERE IDENTIFIER IN ({','.join(['?' for _ in identifiers])})
                  AND HIERARCHY_MODEL = ?
                  AND IS_VALIDATED IS NULL
                  AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
                ORDER BY IDENTIFIER, CHANGE_TIMESTAMP DESC
                """
                pending_data = st.session_state.data_service.session.sql(
                    pending_query,
                    identifiers + [hierarchy_model]
                ).to_pandas()

                if not pending_data.empty:
                    for identifier in identifiers:
                        all_pending_changes[identifier] = pending_data[pending_data['IDENTIFIER'] == identifier]

            # Collect change IDs to delete in batch (instead of individual deletes)
            change_ids_to_delete = []

            for idx, identifier in enumerate(identifiers):
                # Get cached data for this identifier (no database query!)
                current_data_dict = all_current_data.get(identifier, {})
                identifier_pending = all_pending_changes.get(identifier, pd.DataFrame())

                # Check if there are any Manual Entry changes to input fields (not KPI fields) for this identifier
                has_manual_entry_changes = False
                if not identifier_pending.empty:
                    manual_entry_changes = identifier_pending[
                        (identifier_pending['ASSESSMENT_TYPE'] == 'Manual Entry') &
                        (~identifier_pending['FIELD_UPDATED'].str.startswith('KPI'))
                    ]
                    has_manual_entry_changes = not manual_entry_changes.empty

                    if is_admin and identifier == identifiers[0]:
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 Manual Entry Check - {identifier}")
                        st.write(f"  - Total pending changes: {len(identifier_pending)}")
                        st.write(f"  - Manual Entry changes (non-KPI): {len(manual_entry_changes)}")
                        st.write(f"  - has_manual_entry_changes: {has_manual_entry_changes}")
                        if has_manual_entry_changes:
                            st.write(f"  - Manual Entry fields: {manual_entry_changes['FIELD_UPDATED'].tolist()}")

                # Create changelog entry for each KPI field
                for kpi_field, new_score in kpi_scores.items():
                    # Get old score from cached validated data (no query!)
                    old_score = None
                    if current_data_dict and kpi_field in current_data_dict:
                        old_score = current_data_dict[kpi_field] if not pd.isna(current_data_dict.get(kpi_field)) else None

                    # Check if KPI already exists in pending changes (using cached data!)
                    existing_pending = identifier_pending[identifier_pending['FIELD_UPDATED'] == kpi_field] if not identifier_pending.empty else pd.DataFrame()

                    if not existing_pending.empty:
                        existing_assessment_type = existing_pending.iloc[0].get('ASSESSMENT_TYPE', '')
                        # Get the stored KPI value from pending change to compare with calculated value
                        existing_kpi_value_raw = existing_pending.iloc[0].get('NEW_VALUE')
                        try:
                            existing_kpi_value = int(float(existing_kpi_value_raw)) if existing_kpi_value_raw is not None else None
                        except (ValueError, TypeError):
                            existing_kpi_value = None

                        # Check if calculated KPI differs from stored KPI (indicates stale data)
                        kpi_value_changed = existing_kpi_value != new_score

                        if is_admin and identifier == identifiers[0] and kpi_field == 'KPI3_Wastetolandfill':
                            st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG Delete Logic - {identifier} {kpi_field}")
                            st.write(f"  - existing_assessment_type: {existing_assessment_type}")
                            st.write(f"  - has_manual_entry_changes: {has_manual_entry_changes}")
                            st.write(f"  - existing_pending count: {len(existing_pending)}")
                            st.write(f"  - existing_kpi_value (stored): {existing_kpi_value}")
                            st.write(f"  - new_score (calculated): {new_score}")
                            st.write(f"  - kpi_value_changed: {kpi_value_changed}")

                        # Skip if Excel Upload KPI exists AND no Manual Entry changes AND KPI value unchanged
                        # If Manual Entry changes exist OR calculated KPI differs from stored, allow recalculation
                        # EXCEPTION: Always create KPI_Ratio and KPIs_fulfilled (summary fields needed for score display)
                        is_summary_field = kpi_field in ('KPI_Ratio', 'KPIs_fulfilled')
                        if existing_assessment_type == 'Excel Upload' and not has_manual_entry_changes and not is_summary_field and not kpi_value_changed:
                            if is_admin and identifier == identifiers[0] and kpi_field == 'KPI3_Wastetolandfill':
                                st.warning(f"🔧 **[ADMIN ONLY]** ⚠️ SKIPPING - Excel Upload exists, no Manual Entry changes, and KPI value unchanged")
                            continue

                        # Collect change IDs for batch delete (instead of immediate delete)
                        # If Excel Upload entries exist AND (Manual Entry changes exist OR KPI value changed), delete ALL Excel Upload entries
                        # If Auto Assessment exists, delete it (only one should exist)
                        if existing_assessment_type == 'Excel Upload' and (has_manual_entry_changes or kpi_value_changed):
                            if is_admin and identifier == identifiers[0] and kpi_field == 'KPI3_Wastetolandfill':
                                st.success(f"🔧 **[ADMIN ONLY]** ✅ COLLECTING {len(existing_pending)} change IDs for deletion")
                            # Delete ALL Excel Upload entries for this KPI field (not just first one)
                            for _, row in existing_pending.iterrows():
                                change_ids_to_delete.append(row['CHANGE_ID'])
                        else:
                            if is_admin and identifier == identifiers[0] and kpi_field == 'KPI3_Wastetolandfill':
                                st.info(f"🔧 **[ADMIN ONLY]** 📝 COLLECTING 1 change ID (Auto Assessment or other)")
                            # Auto Assessment or other - delete single entry
                            old_change_id = existing_pending.iloc[0]['CHANGE_ID']
                            change_ids_to_delete.append(old_change_id)

                    # Only create changelog if there's actually a change or it's a new record
                    is_new_record = not current_data_dict
                    if is_new_record or old_score != new_score:
                        # Convert pandas/numpy types to native Python types for Snowflake compatibility
                        # Snowflake doesn't support int64 binding directly (error 25S001)
                        def convert_to_native(value):
                            if value is None:
                                return None
                            if isinstance(value, (int, float)):
                                return int(value) if isinstance(value, int) else float(value)
                            # Handle pandas/numpy types
                            if hasattr(value, 'item'):
                                return value.item()
                            return value

                        # Get division from current data (same pattern as Excel Upload)
                        # Handle both 'Division' and 'DIVISION' (Snowflake column name case varies)
                        item_division = current_data_dict.get('TEMP_DIVISION') or current_data_dict.get('Division') or current_data_dict.get('DIVISION')
                        # For PL code expansion, also get division from cid_tree_level_map
                        if not item_division and identifier in cid_tree_level_map:
                            item_division = cid_tree_level_map[identifier].get('division')

                        # Get file_path from existing pending changes if available
                        item_file_path = None
                        if not identifier_pending.empty:
                            file_paths = identifier_pending['FILE_PATH'].dropna().unique()
                            if len(file_paths) > 0:
                                item_file_path = file_paths[0]

                        # Determine the correct hierarchy level for this identifier
                        # For MIXED_CID_LEVELS (from PL code expansion), each CID has its own level
                        if is_mixed_cid_levels and identifier in cid_tree_level_map:
                            identifier_level = cid_tree_level_map[identifier].get('cid_level', 'CID Level 5')
                        else:
                            identifier_level = hierarchy_level

                        all_kpi_changes.append({
                            'hierarchy_model': hierarchy_model,
                            'hierarchy_level': identifier_level,  # Use individual CID level
                            'identifier': identifier,
                            'field_updated': kpi_field,
                            'old_value': convert_to_native(old_score),
                            'new_value': convert_to_native(new_score),
                            'user_comment': "Auto-calculated KPI score from field changes (batch)",
                            'assessment_type': "Auto Assessment",
                            'division': item_division,
                            'file_path': item_file_path
                        })

            # Batch delete old KPI entries (Excel Upload or Auto Assessment)
            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** 🔍 Batch Delete Summary")
                st.write(f"  - Total change IDs collected: {len(change_ids_to_delete)}")
                st.write(f"  - Total KPI changes to insert: {len(all_kpi_changes)}")
                if len(change_ids_to_delete) == 0:
                    st.warning(f"🔧 **[ADMIN ONLY]** ⚠️ No change IDs to delete - batch delete will NOT execute")

            if change_ids_to_delete:
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** ⚡ Batch deleting {len(change_ids_to_delete)} old KPI entries in ONE query (was {len(change_ids_to_delete)} queries)")

                # Convert numpy int64 to native Python int for Snowflake binding
                change_ids_native = [int(cid) if hasattr(cid, 'item') else cid for cid in change_ids_to_delete]

                delete_query = f"""
                DELETE FROM {st.session_state.change_log_service.change_log_table}
                WHERE CHANGE_ID IN ({','.join(['?' for _ in change_ids_native])})
                """
                st.session_state.data_service.session.sql(delete_query, change_ids_native).collect()

            # Step 3: Batch insert all KPI changes in ONE database operation
            if all_kpi_changes:
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** ⚡ Batch inserting {len(all_kpi_changes)} KPI changelog entries in ONE query...")

                result = st.session_state.change_log_service.add_changes_batch(all_kpi_changes)

                if result:
                    assessment_count = len(identifiers)
                    logger.info(f"✅ BATCH OPTIMIZATION: Calculated once, inserted {len(all_kpi_changes)} KPI changes for {len(identifiers)} identifiers")

                    if is_admin:
                        st.success(f"🔧 **[ADMIN ONLY]** ⚡ **BATCH COMPLETE**: {len(identifiers)} items processed with {len(all_kpi_changes)} KPI changes in ONE insert")
                        st.info(f"📊 **Performance**: {len(identifiers)} calculations → 1 calculation | {len(all_kpi_changes)} inserts → 1 batch insert")

                        # Show KPI scores (same for all)
                        with st.expander(f"🔧 [ADMIN ONLY] 🔍 Debug: Batch KPI Scores", expanded=not auto_collapse):
                            st.markdown(f"**KPI Scores (identical for all {len(identifiers)} items):**")
                            st.json(kpi_scores)
                            st.caption(f"Applied to: {', '.join(identifiers[:5])}{'...' if len(identifiers) > 5 else ''}")
                else:
                    logger.error(f"Failed to batch insert KPI changes")
                    if is_admin:
                        st.error(f"🔧 **[ADMIN ONLY]** ❌ Batch insert failed")
            else:
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** ℹ️ No new KPI changes to save (all KPI scores match existing data)")

            # Return early - batch processing complete
            return

        # STANDARD PROCESSING: Individual items or non-batch uploads
        if is_admin and (not is_batch or identifiers[0] == identifiers[0]):
            st.success(f"✅ **[CHECKPOINT 3]** Entering STANDARD PROCESSING loop for {len(identifiers)} identifiers")

        for identifier in identifiers:
            # Silent processing - no spinner
            if is_admin and (not is_batch or identifier == identifiers[0]):
                st.info(f"🔧 **[CHECKPOINT 4]** Processing identifier: {identifier}")

            # IMPORTANT: Always check for pending changes FIRST
            # This ensures Excel uploads use the new data, not old validated data
            pending_changes = st.session_state.change_log_service.get_pending_changes_for_item(
                identifier, hierarchy_model
            )

            if is_admin and (not is_batch or identifier == identifiers[0]):
                st.write(f"  - Retrieved {len(pending_changes)} total pending changes")

            # Filter to exclude Auto Assessment changes (we only want field data, not KPI scores)
            if not pending_changes.empty:
                field_changes = pending_changes[pending_changes['ASSESSMENT_TYPE'] != 'Auto Assessment']
            else:
                field_changes = pd.DataFrame()

            if not field_changes.empty:
                # Use pending changes for assessment
                # Only show info for first item in batch to avoid repetition
                if is_admin and (not is_batch or identifier == identifiers[0]):
                    st.info(f"🔧 **[ADMIN ONLY]** ℹ️ Found {len(field_changes)} pending field changes for {identifier}, using for assessment...")

                # Get data from main table as baseline (for Product Line, this might return child GP IDs)
                baseline_data = st.session_state.data_service.get_data(identifier, hierarchy_level, hierarchy_model)

                # Start with baseline if available, otherwise empty dict
                if not baseline_data.empty:
                    # For Product Line assessments, baseline might be aggregated from children
                    # Use the first row as baseline
                    reconstructed_data = baseline_data.iloc[0].to_dict()
                    if is_admin and (not is_batch or identifier == identifiers[0]):
                        st.info(f"🔧 **[ADMIN ONLY]** 📊 Using baseline data from main table, overlaying {len(field_changes)} pending changes")
                else:
                    reconstructed_data = {}
                    if is_admin and (not is_batch or identifier == identifiers[0]):
                        st.info(f"🔧 **[ADMIN ONLY]** 📊 No baseline data, using only pending changes")

                # Overlay pending changes on top of baseline using utility function
                from utils import overlay_pending_changes
                reconstructed_data = overlay_pending_changes(reconstructed_data, field_changes)

                # Convert to DataFrame for assessment
                data = pd.DataFrame([reconstructed_data])

                if is_admin and (not is_batch or identifier == identifiers[0]):
                    st.success(f"🔧 **[ADMIN ONLY]** ✅ Prepared data with {len(field_changes)} pending changes overlaid on baseline")
            else:
                # No pending changes - use validated data from main table
                data = st.session_state.data_service.get_data(identifier, hierarchy_level, hierarchy_model)

                if data.empty:
                    if is_admin and (not is_batch or identifier == identifiers[0]):
                        st.warning(f"🔧 **[ADMIN ONLY]** ⚠️ No data found in main table or change log for {identifier}")
                    continue

                if is_admin and (not is_batch or identifier == identifiers[0]):
                    st.info(f"🔧 **[ADMIN ONLY]** 📊 No pending changes - using validated data from main table")

            # IMPORTANT: Check if there are Manual Entry changes BEFORE deciding whether to use Excel KPIs
            # If Manual Entry changes exist, recalculate KPIs (don't use Excel scores)
            # If NO Manual Entry changes, preserve Excel-extracted KPI scores
            has_manual_entry_changes = False
            if not field_changes.empty:
                manual_entry_changes = field_changes[
                    (field_changes['ASSESSMENT_TYPE'] == 'Manual Entry') &
                    (~field_changes['FIELD_UPDATED'].str.startswith('KPI'))
                ]
                has_manual_entry_changes = not manual_entry_changes.empty

                if is_admin and has_manual_entry_changes:
                    st.info(f"🔧 **[ADMIN ONLY]** 📝 Detected {len(manual_entry_changes)} Manual Entry changes to input fields → will recalculate ALL KPIs (ignoring Excel-extracted scores)")

            # Extract Excel KPI scores (we may or may not use them depending on Manual Entry changes)
            excel_extracted_kpis = {}
            if not field_changes.empty:
                excel_kpi_changes = field_changes[
                    (field_changes['FIELD_UPDATED'].str.startswith('KPI')) &
                    (field_changes['ASSESSMENT_TYPE'] == 'Excel Upload')
                ]
                for _, row in excel_kpi_changes.iterrows():
                    kpi_field = row['FIELD_UPDATED']
                    kpi_value = row['NEW_VALUE']
                    # Parse value if it's a string
                    try:
                        if isinstance(kpi_value, str):
                            kpi_value = json.loads(kpi_value) if kpi_value else 0
                        excel_extracted_kpis[kpi_field] = int(kpi_value)
                    except (json.JSONDecodeError, ValueError, TypeError) as e:
                        logger.warning(f"Failed to parse KPI value for {kpi_field}: {kpi_value}", exception=e)
                        excel_extracted_kpis[kpi_field] = 0

            # Debug: Log what data is being passed to assessment
            if is_admin:
                logger.info(f"Auto-assessment input for {identifier}: {len(data.columns)} fields")
                material_fields_check = ['Product_Total_Weight', 'Product_Sustainable_Material_Mechanical_Recycled',
                                        'Product_Sustainable_Material_Biobased', 'Product_Sustainable_Material_PostIndustrial']
                for field in material_fields_check:
                    if field in data.columns:
                        logger.debug(f"  {field} = {data[field].iloc[0]}")
                    else:
                        logger.warning(f"  {field} = MISSING")

            # Calculate assessment (this may fail for some KPIs if data is incomplete)
            results = st.session_state.assessment_service.calculate_assessment(data, hierarchy_level)

            # Extract KPI scores from the kpi_data key (which has proper field names like KPI1_Design)
            kpi_scores = results.get('kpi_data', {})

            # CRITICAL FIX: Only use Excel-extracted KPIs if NO Manual Entry changes exist
            # If Manual Entry changes exist, the calculated KPIs are correct and should NOT be overridden
            if excel_extracted_kpis and not has_manual_entry_changes:
                logger.info(f"Preserving {len(excel_extracted_kpis)} KPI scores extracted from Excel for {identifier} (no Manual Entry changes detected)")
                kpi_scores.update(excel_extracted_kpis)

                # IMPORTANT: Recalculate summary fields (KPIs_fulfilled, KPI_Ratio) after updating with Excel scores
                # Count only the 8 actual KPI fields (KPI1_Design through KPI8_Recycling), not summary fields
                kpi_fields = ['KPI1_Design', 'KPI2_Sourcing', 'KPI3_Wastetolandfill', 'KPI4_PackagingandLogistics',
                             'KPI5_Efficiency', 'KPI6_Lifetime', 'KPI7_Takeback', 'KPI8_Recycling']
                kpis_fulfilled = sum(1 for kpi in kpi_fields if kpi_scores.get(kpi, 0) == 1)
                kpi_ratio = kpis_fulfilled / 8.0

                # Update summary fields in kpi_scores
                kpi_scores['KPIs_fulfilled'] = kpis_fulfilled
                kpi_scores['KPI_Ratio'] = kpi_ratio

                logger.info(f"Recalculated summary after Excel override: {kpis_fulfilled}/8 KPIs ({kpi_ratio:.1%})")
            elif excel_extracted_kpis and has_manual_entry_changes:
                logger.info(f"Ignoring {len(excel_extracted_kpis)} Excel KPI scores due to {len(manual_entry_changes)} Manual Entry changes - using calculated KPIs instead")
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** 🔄 Using calculated KPI scores (ignoring Excel) because user made Manual Entry changes")

            # Debug: Log what we're about to save
            logger.info(f"Auto-assessment for {identifier}: {len(kpi_scores)} KPI fields extracted")
            logger.debug(f"KPI scores: {kpi_scores}")

            # Collect KPI results for batch display (don't show yet)
            if is_admin:
                batch_kpi_results[identifier] = kpi_scores

            if not kpi_scores:
                logger.warning(f"No KPI scores extracted for {identifier} - skipping save")
                if is_admin:
                    st.error(f"🔧 **[ADMIN ONLY]** ⚠️ No KPI scores extracted - skipping database save")
                continue

            # Save KPI scores to change log for 4-eye validation
            # This allows validators to see proposed scores before approval
            current_data = st.session_state.data_service.get_data(identifier, hierarchy_level, hierarchy_model)

            # Get pending changes to check for existing KPI scores
            pending_changes = st.session_state.change_log_service.get_pending_changes_for_item(
                identifier, hierarchy_model
            )

            # Get division from current data (same pattern as Excel Upload)
            # Handle both 'Division' and 'DIVISION' (Snowflake column name case varies)
            item_division = None
            if not current_data.empty:
                item_division = current_data.iloc[0].get('TEMP_DIVISION') or current_data.iloc[0].get('Division') or current_data.iloc[0].get('DIVISION')
            # Get file_path from existing pending changes if available
            item_file_path = None
            if not pending_changes.empty and 'FILE_PATH' in pending_changes.columns:
                file_paths = pending_changes['FILE_PATH'].dropna().unique()
                if len(file_paths) > 0:
                    item_file_path = file_paths[0]

            kpi_changes_saved = 0

            # Check if there are any Manual Entry changes to input fields (not KPI fields)
            # If yes, user has changed data after Excel upload → allow Auto Assessment to replace Excel KPIs
            has_manual_entry_changes = False
            if not pending_changes.empty:
                manual_entry_changes = pending_changes[
                    (pending_changes['ASSESSMENT_TYPE'] == 'Manual Entry') &
                    (~pending_changes['FIELD_UPDATED'].str.startswith('KPI'))
                ]
                has_manual_entry_changes = not manual_entry_changes.empty

                if is_admin and has_manual_entry_changes:
                    st.info(f"🔧 **[ADMIN ONLY]** 📝 Detected {len(manual_entry_changes)} Manual Entry changes to input fields → will recalculate KPIs and replace Excel-extracted scores")

            if is_admin and (not is_batch or identifier == identifiers[0]):
                st.success(f"✅ **[CHECKPOINT 5]** Starting KPI save loop - {len(kpi_scores)} KPI fields to process")
                st.write(f"  - has_manual_entry_changes: {has_manual_entry_changes}")
                st.write(f"  - KPI fields: {list(kpi_scores.keys())}")

            for kpi_field, new_score in kpi_scores.items():
                if is_admin and (not is_batch or identifier == identifiers[0]) and kpi_field == 'KPI3_Wastetolandfill':
                    st.info(f"🔧 **[CHECKPOINT 6]** Processing {kpi_field}, new_score = {new_score}")
                # Get current validated KPI score from main table
                old_score = None
                if not current_data.empty and kpi_field in current_data.columns:
                    old_score = current_data.iloc[0][kpi_field] if not pd.isna(current_data.iloc[0][kpi_field]) else None

                # Check if there's already a pending change for this KPI field
                existing_pending = pending_changes[pending_changes['FIELD_UPDATED'] == kpi_field] if not pending_changes.empty else pd.DataFrame()

                if is_admin and (not is_batch or identifier == identifiers[0]) and kpi_field == 'KPI3_Wastetolandfill':
                    st.info(f"🔧 **[CHECKPOINT 7]** Checked for existing pending {kpi_field}")
                    st.write(f"  - existing_pending rows found: {len(existing_pending)}")
                    if not existing_pending.empty:
                        st.write(f"  - ASSESSMENT_TYPEs: {existing_pending['ASSESSMENT_TYPE'].unique().tolist()}")

                if not existing_pending.empty:
                    # There's already a pending KPI score
                    existing_value = existing_pending.iloc[0]['NEW_VALUE']
                    existing_assessment_type = existing_pending.iloc[0].get('ASSESSMENT_TYPE', '')

                    # DEBUG: Show what we found
                    if is_admin and (not is_batch or identifier == identifiers[0]) and kpi_field == 'KPI3_Wastetolandfill':
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Found existing pending for {kpi_field}")
                        st.write(f"  - existing_pending rows: {len(existing_pending)}")
                        st.write(f"  - existing_assessment_type: '{existing_assessment_type}'")
                        st.write(f"  - existing_value: {existing_value}")
                        st.write(f"  - has_manual_entry_changes: {has_manual_entry_changes}")

                    # IMPORTANT: Preserve Excel-extracted KPI scores UNLESS user has made Manual Entry changes
                    # Logic:
                    # - If Excel Upload KPI exists AND no Manual Entry changes → preserve Excel KPI
                    # - If Excel Upload KPI exists AND Manual Entry changes exist → recalculate (replace Excel KPI)
                    # EXCEPTION: Always create KPI_Ratio and KPIs_fulfilled (summary fields needed for score display)
                    is_summary_field = kpi_field in ('KPI_Ratio', 'KPIs_fulfilled')
                    if existing_assessment_type == 'Excel Upload' and not has_manual_entry_changes and not is_summary_field:
                        logger.info(f"Skipping Auto Assessment for {kpi_field} - Excel Upload score takes precedence (value: {existing_value})")
                        continue  # Skip to next KPI - don't replace Excel score

                    # If we reach here and it's an Excel Upload KPI, it means Manual Entry changes exist
                    # Log that we're replacing the Excel KPI with recalculated value
                    if existing_assessment_type == 'Excel Upload' and has_manual_entry_changes:
                        if is_admin:
                            st.info(f"🔧 **[ADMIN ONLY]** 🔄 Replacing Excel-extracted {kpi_field} = {existing_value} with recalculated value = {new_score} (due to Manual Entry changes)")
                        logger.info(f"Replacing Excel-extracted {kpi_field} = {existing_value} with recalculated {new_score} due to Manual Entry changes")

                    # Parse existing value if it's a string
                    try:
                        if isinstance(existing_value, str):
                            existing_value = json.loads(existing_value) if existing_value else None
                    except (json.JSONDecodeError, ValueError, TypeError) as e:
                        logger.debug(f"Could not parse existing value for {kpi_field} as JSON, using as-is", exception=e)
                        pass

                    # Only replace if the value is different
                    if is_admin and (not is_batch or identifier == identifiers[0]) and kpi_field == 'KPI3_Wastetolandfill':
                        st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Checking deletion condition for {kpi_field}")
                        st.write(f"  - existing_value: {existing_value} (type: {type(existing_value)})")
                        st.write(f"  - new_score: {new_score} (type: {type(new_score)})")
                        st.write(f"  - existing_value != new_score: {existing_value != new_score}")
                        st.write(f"  - existing_pending rows: {len(existing_pending)}")

                    if existing_value != new_score:
                        if is_admin and (not is_batch or identifier == identifiers[0]) and kpi_field == 'KPI3_Wastetolandfill':
                            st.success(f"🔧 **[CHECKPOINT 8]** ENTERING DELETION LOOP for {kpi_field}")
                            st.write(f"  - existing_value: {existing_value}")
                            st.write(f"  - new_score: {new_score}")
                            st.write(f"  - Will delete {len(existing_pending)} entries")

                        # Delete ALL old pending KPI scores (not just the first one)
                        # This fixes bug where multiple Excel Upload entries exist for same KPI
                        deleted_count = 0
                        for idx, row in existing_pending.iterrows():
                            old_change_id = row['CHANGE_ID']
                            if is_admin and (not is_batch or identifier == identifiers[0]) and kpi_field == 'KPI3_Wastetolandfill':
                                st.write(f"  - Attempting to delete CHANGE_ID: {old_change_id} (type: {type(old_change_id)})")

                            result = st.session_state.change_log_service.delete_pending_change(old_change_id)

                            if is_admin and (not is_batch or identifier == identifiers[0]) and kpi_field == 'KPI3_Wastetolandfill':
                                if result:
                                    st.success(f"    ✅ Successfully deleted CHANGE_ID: {old_change_id}")
                                    deleted_count += 1
                                else:
                                    st.error(f"    ❌ Failed to delete CHANGE_ID: {old_change_id}")

                        if is_admin and (not is_batch or identifier == identifiers[0]) and kpi_field == 'KPI3_Wastetolandfill':
                            st.info(f"🔧 **[CHECKPOINT 9]** Deletion loop complete: {deleted_count}/{len(existing_pending)} deleted")

                        # Determine the correct hierarchy level for this identifier
                        # For MIXED_CID_LEVELS (from PL code expansion), each CID has its own level
                        if is_mixed_cid_levels and identifier in cid_tree_level_map:
                            identifier_level = cid_tree_level_map[identifier].get('cid_level', 'CID Level 5')
                        else:
                            identifier_level = hierarchy_level

                        # Create new KPI score record
                        change_id = st.session_state.change_log_service.add_change_to_log(
                            hierarchy_model=hierarchy_model,
                            hierarchy_level=identifier_level,  # Use individual CID level
                            identifier=identifier,
                            field_updated=kpi_field,
                            old_value=old_score,
                            new_value=new_score,
                            user_comment="Auto-calculated KPI score from field changes (updated)",
                            assessment_type="Auto Assessment",
                            division=item_division,
                            file_path=item_file_path
                        )
                        if change_id:
                            kpi_changes_saved += 1
                            logger.debug(f"Replaced pending KPI {kpi_field} = {new_score} for {identifier}")
                else:
                    # No pending change - only log if there's actually a change from validated value
                    if current_data.empty or old_score != new_score:
                        # Determine the correct hierarchy level for this identifier
                        if is_mixed_cid_levels and identifier in cid_tree_level_map:
                            identifier_level = cid_tree_level_map[identifier].get('cid_level', 'CID Level 5')
                        else:
                            identifier_level = hierarchy_level

                        change_id = st.session_state.change_log_service.add_change_to_log(
                            hierarchy_model=hierarchy_model,
                            hierarchy_level=identifier_level,  # Use individual CID level
                            identifier=identifier,
                            field_updated=kpi_field,
                            old_value=old_score,
                            new_value=new_score,
                            user_comment="Auto-calculated KPI score from field changes",
                            assessment_type="Auto Assessment",
                            division=item_division,
                            file_path=item_file_path
                        )
                        if change_id:
                            kpi_changes_saved += 1
                            logger.debug(f"Saved KPI {kpi_field} = {new_score} to change log for {identifier}")

            assessment_count += 1
            logger.info(f"Successfully saved/updated {kpi_changes_saved} KPI scores to change log for {identifier}")

        # Admin debug: Show KPI score changes
        if is_admin and batch_kpi_results:
            with st.expander(f"🔧 [ADMIN ONLY] 🔍 Debug: Auto-Assessment KPI Scores", expanded=not auto_collapse):
                st.markdown(f"**KPI Scores Calculated and Saved to Change Log:**")
                st.markdown(f"- **Identifiers processed**: {assessment_count}")

                # For batch uploads, check if all items have identical KPI scores
                if is_batch and len(batch_kpi_results) > 1:
                    # Check if all KPI scores are identical
                    first_kpi = list(batch_kpi_results.values())[0]
                    all_identical = all(kpi_scores == first_kpi for kpi_scores in batch_kpi_results.values())

                    if all_identical:
                        st.info(f"📋 All {len(identifiers)} items have identical KPI scores (showing once):")
                        st.json(first_kpi)
                        st.caption(f"Applies to: {', '.join(identifiers[:5])}{'...' if len(identifiers) > 5 else ''}")
                    else:
                        st.warning("⚠️ Items have different KPI scores (showing individually)")
                        st.markdown("---")
                        # Show each identifier's KPI scores
                        for identifier, kpi_scores in batch_kpi_results.items():
                            st.markdown(f"**{identifier}:**")
                            st.json(kpi_scores)
                            st.markdown("---")
                else:
                    # Single item or non-batch - show normally
                    for identifier, kpi_scores in batch_kpi_results.items():
                        st.markdown(f"**{identifier}:**")
                        st.json(kpi_scores)

        # Silent success - no messages for users

    except Exception as e:
        st.error(f"Error running auto-assessment: {str(e)}")
        logger.error(f"Auto-assessment error", exception=e)


def save_kpi_scores_to_main_table(identifier, hierarchy_level, hierarchy_model, kpi_data):
    """Save KPI scores directly to main assessment table"""
    try:
        from snowflake.snowpark.context import get_active_session
        session = get_active_session()

        logger.info(f"Saving KPI scores for {identifier}, model: {hierarchy_model}, level: {hierarchy_level}")
        logger.debug(f"KPI data to save: {kpi_data}")

        # Build UPDATE query based on hierarchy
        set_clauses = []
        values = []

        for kpi_name, score in kpi_data.items():
            set_clauses.append(f'"{kpi_name}" = ?')
            values.append(score)

        # Add metadata (use UTC timestamp cast to TIMESTAMP_NTZ to match column type)
        set_clauses.append("LAST_MODIFIED = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ")
        set_clauses.append('MODIFIED_BY = ?')
        values.append(st.session_state.get('username', 'System'))

        # Build WHERE clause
        if hierarchy_model == "Offering Tree (CID)":
            where_clause = 'HIERARCHY_MODEL = ? AND "CID" = ?'
            values.extend([hierarchy_model, identifier])
        else:  # Product Line (GPID)
            if hierarchy_level == "GP ID":
                where_clause = 'HIERARCHY_MODEL = ? AND "GP ID" = ?'
            elif hierarchy_level == "Product Group":
                where_clause = 'HIERARCHY_MODEL = ? AND "Product Group" = ?'
            elif hierarchy_level == "Product Line 1":
                where_clause = 'HIERARCHY_MODEL = ? AND "Product Line 1 Code" = ?'
            elif hierarchy_level == "Product Line 2":
                where_clause = 'HIERARCHY_MODEL = ? AND "Product Line 2 Code" = ?'
            elif hierarchy_level == "Product Line 3":
                where_clause = 'HIERARCHY_MODEL = ? AND "Product Line 3 Code" = ?'
            else:
                where_clause = 'HIERARCHY_MODEL = ? AND "GP ID" = ?'
            values.extend([hierarchy_model, identifier])

        update_query = f"""
        UPDATE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        SET {', '.join(set_clauses)}
        WHERE {where_clause}
        """

        logger.debug(f"Executing UPDATE query with {len(values)} parameters")

        # TEMPORARY DEBUG: Show admin users what's happening
        from config import is_current_user_admin
        is_admin = is_current_user_admin()

        if is_admin:
            st.info(f"🔧 **[ADMIN ONLY]** DEBUG: About to UPDATE T_CIRCULARITY_ASSESSMENTS for {identifier}")
            st.code(update_query)
            st.write(f"Parameters: {len(values)} values")

        result = session.sql(update_query, values).collect()

        # Check if any rows were updated
        rows_updated = len(result) if result else 0
        logger.info(f"UPDATE completed for {identifier}: {rows_updated} rows affected")

        if is_admin:
            st.success(f"🔧 **[ADMIN ONLY]** ✅ UPDATE executed: {rows_updated} rows affected")

        if rows_updated == 0:
            logger.warning(f"UPDATE affected 0 rows for {identifier} - record might not exist or WHERE clause didn't match")
            if is_admin:
                st.warning(f"🔧 **[ADMIN ONLY]** ⚠️ UPDATE affected 0 rows - WHERE clause may not have matched any records")

        # Clear cached data to ensure Reports tab shows updated scores
        st.cache_data.clear()

    except Exception as e:
        logger.error(f"Error saving KPI scores", exception=e, identifier=identifier)
        logger.error(f"Query: {update_query if 'update_query' in locals() else 'N/A'}")
        logger.error(f"Values: {values if 'values' in locals() else 'N/A'}")
        raise


def validate_tab_data(data, tab_name):
    """Validate only the data relevant to the current tab"""
    # Define which validation methods apply to each tab
    tab_validations = {
        'Essential': [],  # No specific KPI validations, just general
        'Design': ['validate_kpi1_design'],
        'Sourcing': ['validate_kpi2_sourcing'],
        'Waste Landfill': ['validate_kpi3_waste'],
        'Packaging': ['validate_kpi4_packaging'],
        'Efficiency': ['validate_kpi5_efficiency'],
        'Lifetime': ['validate_kpi6_lifetime'],
        'Takeback': ['validate_kpi7_takeback'],
        'Recycling': ['validate_kpi8_recycling'],
        'EcoSolutions': []  # No specific KPI, just general validation
    }

    validator = st.session_state.validator
    errors = []
    warnings = []

    # Run tab-specific validations
    validation_methods = tab_validations.get(tab_name, [])
    for method_name in validation_methods:
        method = getattr(validator, method_name, None)
        if method:
            try:
                tab_errors, tab_warnings = method(data)
                errors.extend(tab_errors)
                warnings.extend(tab_warnings)
            except Exception as e:
                logger.error(f"Validation error in {method_name}: {e}")

    # Run general validation (EPD, LCA, etc.) - only for relevant fields
    general_errors, general_warnings = validator._validate_general(data)
    errors.extend(general_errors)
    warnings.extend(general_warnings)

    # Display results
    if not errors and not warnings:
        st.success(f"✅ {tab_name} validation passed! No errors or warnings found.")
    else:
        if errors:
            st.error(f"❌ {tab_name} validation found {len(errors)} error(s):")
            for error in errors:
                st.error(f"  • {error}")
        if warnings:
            st.warning(f"⚠️ {tab_name} validation found {len(warnings)} warning(s):")
            for warning in warnings:
                st.warning(f"  • {warning}")


def validate_data(data):
    """Validate ALL data using validator service (for full validation)"""
    validation_result = st.session_state.validator.validate(data)
    if validation_result['is_valid']:
        st.success("Validation passed!")
    else:
        st.error("Validation failed:")
        for error in validation_result['errors']:
            st.error(f"  • {error}")


def preview_changes(identifiers_list, hierarchy_level, data):
    """Preview changes before saving"""
    if len(identifiers_list) == 1:
        show_delta_preview(identifiers_list[0], hierarchy_level, data)
    else:
        st.info(f"Preview for first item: {identifiers_list[0]}")
        show_delta_preview(identifiers_list[0], hierarchy_level, data)


def show_delta_preview(identifier, hierarchy_level, new_data):
    """Show preview of what will change"""
    existing_data = st.session_state.data_service.get_data(identifier, hierarchy_level)
    
    if existing_data.empty:
        st.info("📍 This will be a new entry")
        return True
    
    delta = st.session_state.data_service._compare_for_delta(new_data, existing_data)
    
    if not delta['has_changes']:
        st.warning("⚠️ No changes detected from current data")
        return False
    
    st.markdown("### 🔄 Changes to be saved:")
    
    changes_df = pd.DataFrame([
        {
            'Field': field,
            'Current Value': existing_data.iloc[0].get(field, 'N/A'),
            'New Value': value,
            'Status': '🔄 Changed'
        }
        for field, value in delta['changes'].items()
    ])
    
    if not changes_df.empty:
        st.dataframe(changes_df, use_container_width=True, hide_index=True)
    
    if delta['unchanged']:
        st.info(f"ℹ️ {len(delta['unchanged'])} fields will remain unchanged")
    
    return True


def save_manual_data(identifiers_list, hierarchy_level, clean_data, use_delta, hierarchy_model="Product Line (GPID)"):
    """Save manually entered data with race condition protection"""

    # Use session lock to prevent concurrent saves
    try:
        with SessionStateLock.acquire('manual_data_save', owner='save_manual_data', timeout=10.0):
            _save_manual_data_locked(identifiers_list, hierarchy_level, clean_data, use_delta, hierarchy_model)
    except TimeoutError:
        st.error("❌ Another save operation is in progress. Please wait and try again.")
        logger.warning("Manual data save blocked - another save in progress")


def _save_manual_data_locked(identifiers_list, hierarchy_level, clean_data, use_delta, hierarchy_model="Product Line (GPID)"):
    """Internal save function with lock held"""

    # **SECURITY: RLS validation MUST happen BEFORE any saves (including CID)**
    can_save, blocked_identifiers = validate_rls_permissions(identifiers_list, hierarchy_level, hierarchy_model)

    if not can_save:
        st.error(f"❌ Cannot save - no permission for: {', '.join(blocked_identifiers)}")
        return

    if len(identifiers_list) > 1:
        save_multiple_items(identifiers_list, hierarchy_level, clean_data, use_delta, hierarchy_model)
    else:
        save_single_item(identifiers_list[0], hierarchy_level, clean_data, use_delta, hierarchy_model)


def validate_rls_permissions(identifiers_list, hierarchy_level, hierarchy_model="Product Line (GPID)"):
    """Validate RLS permissions for identifiers"""
    if not identifiers_list:
        return True, []

    try:
        # Get details for the identifiers
        details = st.session_state.data_service.get_identifier_details(
            identifiers_list, hierarchy_model, hierarchy_level
        )

        # Check RLS permissions using the correct method
        allowed, blocked = st.session_state.data_service.check_rls_permission(
            identifiers_list, hierarchy_model, details
        )

        return len(blocked) == 0, blocked

    except Exception as e:
        st.warning(f"Could not validate permissions: {str(e)}")
        # In case of error, allow the operation but warn user
        return True, []


def save_multiple_items(identifiers_list, hierarchy_level, clean_data, use_delta, hierarchy_model):
    """Save multiple items via change log (4-eye validation)"""
    progress = st.progress(0)
    status_text = st.empty()

    status_text.text(f"Submitting changes for {len(identifiers_list)} items...")
    progress.progress(0.3)

    try:
        # Initialize change log service if needed
        if 'change_log_service' not in st.session_state:
            from SERVICES.change_log_service import ChangeLogService
            from snowflake.snowpark.context import get_active_session
            session = get_active_session()
            st.session_state.change_log_service = ChangeLogService(session)

        change_log_service = st.session_state.change_log_service
        changes_submitted = 0

        # Create change records for each identifier
        for idx, identifier in enumerate(identifiers_list):
            # Get current data for comparison
            current_data = st.session_state.data_service.get_data(
                identifier, hierarchy_level, hierarchy_model
            )

            # Log each field as a change
            for field, new_value in clean_data.items():
                old_value = None
                if not current_data.empty and field in current_data.columns:
                    old_value = current_data.iloc[0][field] if not pd.isna(current_data.iloc[0][field]) else None

                # Only log if there's actually a change (or it's a new record)
                if current_data.empty or old_value != new_value:
                    change_id = change_log_service.add_change_to_log(
                        hierarchy_model=hierarchy_model,
                        hierarchy_level=hierarchy_level,
                        identifier=identifier,
                        field_updated=field,
                        old_value=old_value,
                        new_value=new_value,
                        user_comment="Manual entry: Full save",
                        assessment_type="Manual Entry"
                    )
                    if change_id:
                        changes_submitted += 1

            # Update progress
            progress.progress(0.3 + (0.5 * (idx + 1) / len(identifiers_list)))

        progress.progress(0.8)
        status_text.text("Running assessments...")

        # Auto-run assessments
        auto_run_assessments_and_save(identifiers_list, hierarchy_level, hierarchy_model)

        result = {
            'success': True,
            'changes_submitted': changes_submitted,
            'identifiers_count': len(identifiers_list)
        }

        progress.progress(1.0)
        status_text.text("Complete!")

        # Update session activity on successful save
        if result.get('success'):
            update_activity()

        # Show outcome
        if result.get('changes_submitted', 0) > 0:
            st.success(f"✅ Saved {result['changes_submitted']} change(s) for {result['identifiers_count']} item(s) - pending validation")
        else:
            st.info("ℹ️ No changes detected")

        # Clear progress indicators
        import time
        time.sleep(0.5)
        progress.empty()
        status_text.empty()

    except Exception as e:
        logger.error("Multi-item save failed", exception=e)
        st.error(f"❌ Failed to submit changes: {str(e)}")
        progress.empty()
        status_text.empty()


def display_multi_save_results(results, progress, status_text):
    """Display results of multi-item save"""
    progress.empty()
    status_text.empty()
    
    if results['unchanged'] > 0:
        st.info(f"📊 {results['unchanged']} items had no changes")
    if results['updated'] > 0:
        st.success(f"✅ Updated {results['updated']} items")
    if results['failed'] > 0:
        st.error(f"❌ Failed to update {results['failed']} items")


def save_single_item(identifier, hierarchy_level, clean_data, use_delta, hierarchy_model):
    """Save a single item via change log (4-eye validation)"""
    try:
        # Initialize change log service if needed
        if 'change_log_service' not in st.session_state:
            from SERVICES.change_log_service import ChangeLogService
            from snowflake.snowpark.context import get_active_session
            session = get_active_session()
            st.session_state.change_log_service = ChangeLogService(session)

        change_log_service = st.session_state.change_log_service
        changes_submitted = 0

        # Get current data for comparison
        current_data = st.session_state.data_service.get_data(
            identifier, hierarchy_level, hierarchy_model
        )

        # Log each field as a change
        for field, new_value in clean_data.items():
            old_value = None
            if not current_data.empty and field in current_data.columns:
                old_value = current_data.iloc[0][field] if not pd.isna(current_data.iloc[0][field]) else None

            # Only log if there's actually a change (or it's a new record)
            if current_data.empty or old_value != new_value:
                change_id = change_log_service.add_change_to_log(
                    hierarchy_model=hierarchy_model,
                    hierarchy_level=hierarchy_level,
                    identifier=identifier,
                    field_updated=field,
                    old_value=old_value,
                    new_value=new_value,
                    user_comment="Manual entry: Full save",
                    assessment_type="Manual Entry"
                )
                if change_id:
                    changes_submitted += 1

        # Auto-run assessment
        auto_run_assessments_and_save([identifier], hierarchy_level, hierarchy_model)

        # Update session activity
        update_activity()

        # Show result
        if changes_submitted > 0:
            st.success(f"✅ Saved {changes_submitted} change(s) - pending validation")
            st.balloons()
        else:
            st.info("ℹ️ No changes detected")

    except Exception as e:
        st.error(f"Error saving data: {str(e)}")


def render_current_data_view(identifier, hierarchy_level, hierarchy_model="Product Line (GPID)"):
    """View current data with inheritance indicators"""
    st.markdown("### Current Data View")
    
    # Get data based on hierarchy model
    if hierarchy_model == "Offering Tree (CID)":
        data = st.session_state.data_service.get_cid_assessments(identifier)
        # Show data source info for admins only
        username = st.session_state.get('username', '').lower()
        if 'data_service' in st.session_state:
            admins = get_system_admins_from_db(st.session_state.data_service.session)
        else:
            from config import SYSTEM_ADMINS
            admins = [a.lower() for a in SYSTEM_ADMINS]
        if username in admins:
            st.info("🔧 [ADMIN ONLY] 📊 **Data Source:** V_CIRCULARITY_ASSESSMENTS_WITH_RLS (CID records)")
    else:
        data = st.session_state.data_service.get_data(identifier, hierarchy_level)
        # Show data source info for admins only
        username = st.session_state.get('username', '').lower()
        if 'data_service' in st.session_state:
            admins = get_system_admins_from_db(st.session_state.data_service.session)
        else:
            from config import SYSTEM_ADMINS
            admins = [a.lower() for a in SYSTEM_ADMINS]
        if username in admins:
            st.info("🔧 [ADMIN ONLY] 📊 **Data Source:** V_CIRCULARITY_ASSESSMENTS_WITH_RLS (GPID records)")

    if data.empty:
        st.warning("No data found for this item")
        return
    
    # Check assessment status
    if 'ASSESSMENT_STATUS' in data.columns:
        display_assessment_status(data)

    # Display appropriate metrics based on hierarchy level
    # Single item levels: "GP ID" (GPID hierarchy) or deepest CID level (CID hierarchy)
    # Aggregated levels: Division, Product Group, etc.
    from config import GPID_HIERARCHY_LEVELS, CID_HIERARCHY_LEVELS
    gpid_deepest = list(GPID_HIERARCHY_LEVELS.keys())[-1]  # GP ID
    cid_deepest = CID_HIERARCHY_LEVELS[-1]  # CID Level 8
    is_single_item = (hierarchy_level == gpid_deepest) or (hierarchy_level == cid_deepest)

    if is_single_item:
        display_single_item_metrics(data)
    else:
        display_aggregated_metrics(data)

    # Show data table
    st.dataframe(data.T, use_container_width=True)
    
    # Download button
    create_download_button(data, identifier, hierarchy_level)


def display_assessment_status(data):
    """Display assessment status information"""
    row = data.iloc[0]
    assessment_status = row.get('ASSESSMENT_STATUS')
    approval_status = row.get('APPROVAL_STATUS')

    # Check approval status first (validated/approved takes priority)
    if approval_status == 'APPROVED':
        st.success("✅ Assessed and Approved")
    elif approval_status == 'PENDING':
        st.info("⏳ Assessment pending validation")
    elif approval_status == 'REJECTED':
        st.error("❌ Assessment rejected")
    # Then check assessment status
    elif assessment_status == 'Inherited':
        parent_id = row.get('PARENT_ASSESSMENT_ID', 'Unknown')
        st.info(f"📊 Assessment inherited from: {parent_id}")

        if st.button("🔄 Override with Direct Assessment"):
            st.session_state.override_inheritance = True
            st.rerun()
    elif assessment_status == 'Direct':
        st.success("✅ Directly assessed")
    elif assessment_status in ['Not Assessed', 'Not Started', 'Pending']:
        st.warning("⚠️ Not yet assessed")
    else:
        # Fallback for unknown status
        st.warning("⚠️ Not yet assessed")


def display_single_item_metrics(data):
    """Display metrics for single item (GPID or CID)"""
    col1, col2, col3, col4 = st.columns(4)
    row = data.iloc[0]

    with col1:
        # KPI Score
        kpis_fulfilled = row.get('KPIs_fulfilled', 0)
        kpi_ratio = row.get('KPI_Ratio', 0)
        if kpis_fulfilled and not pd.isna(kpis_fulfilled):
            st.metric("KPI Score", f"{int(kpis_fulfilled)}/8")
        elif kpi_ratio and not pd.isna(kpi_ratio):
            st.metric("KPI Score", f"{float(kpi_ratio):.1f}%")
        else:
            st.metric("KPI Score", "Not Assessed")

    with col2:
        # Assessment Date
        assessment_date = row.get('ASSESSMENT_DATE')
        if assessment_date and not pd.isna(assessment_date):
            try:
                st.metric("Assessment Date", assessment_date.strftime('%Y-%m-%d'))
            except (AttributeError, ValueError):
                st.metric("Assessment Date", str(assessment_date)[:10])
        else:
            st.metric("Assessment Date", "N/A")

    with col3:
        # Assessed By - only show if actually assessed (not just system import)
        assessed_by = row.get('ASSESSED_BY')
        status = row.get('ASSESSMENT_STATUS', 'Unknown')

        # Hide assessed by if:
        # - Not assessed yet (status not in Direct/Updated/Inherited)
        # - System import (ASSESSED_BY = SYSTEM_CID_IMPORT)
        if assessed_by and not pd.isna(assessed_by) and status in ['Direct', 'Updated', 'Inherited']:
            # Don't show SYSTEM_CID_IMPORT - that's not a real assessment
            if str(assessed_by) != 'SYSTEM_CID_IMPORT':
                # Shorten email if too long
                assessed_by_str = str(assessed_by)
                if len(assessed_by_str) > 20:
                    assessed_by_str = assessed_by_str.split('@')[0]  # Show username only
                st.metric("Assessed By", assessed_by_str)
            else:
                st.metric("Assessed By", "-")
        else:
            st.metric("Assessed By", "-")

    with col4:
        # Assessment Status
        status = row.get('ASSESSMENT_STATUS', 'Unknown')
        if status and not pd.isna(status):
            st.metric("Status", status)
        else:
            st.metric("Status", "Not Started")


def display_aggregated_metrics(data):
    """Display metrics for aggregated data (Product Group, Division, etc.)"""
    col1, col2, col3, col4 = st.columns(4)
    row = data.iloc[0]

    with col1:
        product_count = row.get('product_count', 0)
        st.metric("Products Included", int(product_count) if product_count else 0)

    with col2:
        # Show average KPI score instead of total weight
        kpi_ratio = row.get('KPI_Ratio', 0)
        if kpi_ratio and not pd.isna(kpi_ratio):
            try:
                kpi_ratio_float = float(kpi_ratio)
                st.metric("Avg KPI Score", f"{kpi_ratio_float:.1f}%")
            except (ValueError, TypeError):
                st.metric("Avg KPI Score", "N/A")
        else:
            st.metric("Avg KPI Score", "N/A")

    with col3:
        # Show assessed items count
        from config import ASSESSMENT_FIELD_NAMES
        record_count = row.get('record_count', 0)
        st.metric("Assessed Items", int(record_count) if record_count else 0)

    with col4:
        # Latest assessment date
        assessment_date = row.get('ASSESSMENT_DATE')
        if assessment_date and not pd.isna(assessment_date):
            try:
                st.metric("Latest Assessment", assessment_date.strftime('%Y-%m-%d'))
            except (AttributeError, ValueError):
                st.metric("Latest Assessment", str(assessment_date)[:10])
        else:
            st.metric("Latest Assessment", "N/A")


def create_download_button(data, identifier, hierarchy_level):
    """Create Excel download button"""
    import utils
    utils.create_download_button(
        data,
        f"data_{identifier}_{hierarchy_level}_{datetime.now().strftime('%Y%m%d')}.xlsx"
    )
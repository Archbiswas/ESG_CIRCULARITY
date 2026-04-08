"""
Unified Excel Service for both GPID and CID
Handles Excel import/export operations using centralized KPI definitions
"""

from openpyxl import load_workbook
import streamlit as st
import pandas as pd
from typing import Dict, Any, List, Optional
from datetime import datetime
import io
from config import KPI_DEFINITIONS, FIELD_MAPPING
from SERVICES.logging_service import logger


class ExcelService:
    def __init__(self, data_service, field_mapping=None):
        """Initialize Excel service with data service reference"""
        self.data_service = data_service
        # Use centralized field mapping if not provided (backward compatibility)
        self.field_mapping = field_mapping or FIELD_MAPPING
        self.kpi_definitions = KPI_DEFINITIONS


    def get_stage_files(self, identifier: str, hierarchy_level: str) -> List[Dict]:
        """Get list of previously uploaded files for an identifier"""
        try:
            # Get division for the identifier
            try:
                division = self._get_division_for_identifier(identifier, hierarchy_level)
                # Extract just the abbreviation (e.g., "ELSB Smart Buildings" → "ELSB")
                division_abbrev = division.split()[0] if division and ' ' in division else division
                division_folder = division_abbrev.replace('/', '_').replace('\\', '_')
            except Exception as e:
                logger.warning(f"Could not determine division for {identifier}, using wildcard", exception=e)
                division_folder = "*"  # Use wildcard if division unknown

            # Try new structure first (with division folder)
            stage_path = f"@PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE/{division_folder}/{hierarchy_level}/{identifier}/"

            query = f"LIST {stage_path}"
            result = self.data_service.session.sql(query).to_pandas()

            if not result.empty:
                files = []
                for _, row in result.iterrows():
                    files.append({
                        'name': row['name'],
                        'size': row['size'],
                        'last_modified': row['last_modified']
                    })
                return files

            # If new structure returns nothing, try old structure for backward compatibility
            if division_folder == "*":
                old_stage_path = f"@PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE/{hierarchy_level}/{identifier}/"
                query = f"LIST {old_stage_path}"
                result = self.data_service.session.sql(query).to_pandas()

                if not result.empty:
                    files = []
                    for _, row in result.iterrows():
                        files.append({
                            'name': row['name'],
                            'size': row['size'],
                            'last_modified': row['last_modified']
                        })
                    return files

            return []

        except Exception:
            # Stage path might not exist yet
            return []

    def extract_from_excel(self, file) -> Dict[str, Any]:
        """
        Extract data from Excel file (identical format for GPID and CID)
        Auto-detects hierarchy type and validates identifiers
        """
        try:
            logger.info(f"Extracting data from Excel file", file=file.name if hasattr(file, 'name') else 'unknown')
            workbook = load_workbook(filename=file, data_only=True)

            # Step 1: Auto-detect hierarchy type
            detected_hierarchy = self._detect_hierarchy_type(workbook)
            logger.info(f"Detected hierarchy type: {detected_hierarchy}")
            
            if detected_hierarchy is None:
                # Could not auto-detect, ask user
                hierarchy_choice = st.radio(
                    "Could not auto-detect hierarchy type. Please specify:",
                    ["Product Line (GPID)", "Offering Tree (CID)"],
                    key="excel_hierarchy_choice"
                )
                detected_hierarchy = hierarchy_choice

            # Generate file identifier for file-specific caching
            file_key_suffix = file.name if hasattr(file, 'name') else str(id(file))

            # Step 2: Cache extraction and validation to avoid re-running on dropdown changes
            extraction_cache_key = f"excel_extraction_{file_key_suffix}_{file.size}"

            # Admin debug: Show cache status
            from config import is_current_user_admin
            is_admin = is_current_user_admin()
            if is_admin:
                cache_exists = extraction_cache_key in st.session_state
                st.write(f"🔧 [DEBUG] Extraction cache key: `{extraction_cache_key}`")
                st.write(f"🔧 [DEBUG] Cache exists: {cache_exists}")

            # Check if extraction is already cached
            if extraction_cache_key in st.session_state:
                # Reuse cached extraction and validation
                assessment_info = st.session_state[extraction_cache_key]['assessment_info']
                validation = st.session_state[extraction_cache_key]['validation']
                detected_hierarchy = st.session_state[extraction_cache_key]['detected_hierarchy']
                logger.debug(f"Reusing cached extraction for {file.name}")
            else:
                # Extract identifiers and assessment type (fresh extraction)
                assessment_info = self._extract_assessment_info(workbook, detected_hierarchy)

                if not assessment_info:
                    st.error("Could not extract assessment information")
                    return {}

                # Admin debug: Show extracted identifiers before validation
                if is_admin:
                    extracted_ids = assessment_info.get('identifiers', [])
                    st.write(f"🔧 [DEBUG] Extracted {len(extracted_ids)} identifier(s) from Excel:")
                    st.write(f"  - Identifiers: {extracted_ids}")
                    st.write(f"  - Assessment type: {assessment_info.get('type')}")
                    st.write(f"  - Detected hierarchy level: {assessment_info.get('hierarchy_level')}")

                # Validate identifiers (flexible validation for verified vs unverified)
                validation = self.data_service.validate_identifiers_flexible(
                    assessment_info['identifiers'],
                    detected_hierarchy,
                    assessment_info.get('hierarchy_level', 'GP ID')
                )

                # Cache the extraction and validation results immediately
                # This ensures subsequent reruns (from dropdown changes) don't re-extract
                st.session_state[extraction_cache_key] = {
                    'assessment_info': assessment_info,
                    'validation': validation,
                    'detected_hierarchy': detected_hierarchy
                }
                logger.debug(f"Cached extraction for {file.name}")

            # Admin debug: Show validation results
            if is_admin:
                st.write(f"🔧 [DEBUG] Validation results:")
                st.write(f"  - Verified identifiers: {len(validation.get('verified', []))}")
                st.write(f"  - Unverified identifiers: {len(validation.get('unverified', []))}")
                if validation.get('verified'):
                    st.write(f"  - Verified list: {validation['verified']}")
                if validation.get('unverified'):
                    st.write(f"  - Unverified list: {validation['unverified']}")

            # Track whether user chose to proceed with unverified identifiers
            proceed_with_unverified = False
            excel_upload_division = None  # Initialize for all cases (verified and unverified)
            excel_upload_hierarchy_level_override = None  # Initialize for all cases

            # ========================================================================
            # CID MODE: Detect Product Line codes and offer to expand to individual CIDs
            # ========================================================================
            pl_expansion_key = f"pl_expansion_{file_key_suffix}"
            pl_expanded_cids_key = f"pl_expanded_cids_{file_key_suffix}"

            if detected_hierarchy == "Offering Tree (CID)":
                # Check if any identifiers are PL codes (not actual CIDs)
                all_identifiers = assessment_info.get('identifiers', [])
                pl_detection = self.data_service.detect_cid_pl_codes(all_identifiers)

                if is_admin:
                    st.write(f"🔧 [DEBUG] PL Code Detection:")
                    st.write(f"  - Actual CIDs: {pl_detection['actual_cids']}")
                    st.write(f"  - PL Codes: {list(pl_detection['pl_codes'].keys())}")
                    st.write(f"  - Unverified: {pl_detection['unverified']}")

                # If PL codes were detected, show expansion dialog
                if pl_detection['pl_codes']:
                    st.markdown("---")
                    st.info("📦 **Product Line Codes Detected**")

                    total_cids = 0
                    for pl_code, pl_info in pl_detection['pl_codes'].items():
                        total_cids += pl_info['cid_count']
                        with st.expander(f"**{pl_code}** ({pl_info['pl_level']}) - {pl_info['cid_count']} CIDs", expanded=True):
                            st.write(f"**Division:** {pl_info['division']}")
                            st.write(f"**CIDs under this Product Line:**")

                            # Show first 10 CIDs with their levels
                            for i, detail in enumerate(pl_info['cid_details'][:10]):
                                st.write(f"  - `{detail['cid']}` ({detail['cid_level']}) - {detail['name']}")
                            if len(pl_info['cid_details']) > 10:
                                st.write(f"  - ... and {len(pl_info['cid_details']) - 10} more")

                    # Check if user already confirmed expansion
                    if pl_expansion_key in st.session_state and st.session_state[pl_expansion_key]:
                        # User confirmed - use expanded CIDs
                        expanded_cids = st.session_state.get(pl_expanded_cids_key, [])
                        st.success(f"✅ Expanding to {len(expanded_cids)} individual CID assessments")

                        # Build CID to tree level mapping for proper hierarchy level assignment
                        cid_tree_level_map = {}
                        for pl_code, pl_info in pl_detection['pl_codes'].items():
                            for detail in pl_info['cid_details']:
                                cid_tree_level_map[detail['cid']] = {
                                    'tree_level': detail['tree_level'],
                                    'cid_level': detail['cid_level'],
                                    'division': detail['division'],
                                    'division_code': detail['division_code'],
                                    'ba_code': detail['ba_code']
                                }

                        # Update assessment_info with expanded CIDs
                        assessment_info['identifiers'] = expanded_cids
                        assessment_info['pl_codes_expanded'] = True
                        assessment_info['original_pl_codes'] = list(pl_detection['pl_codes'].keys())
                        assessment_info['cid_tree_level_map'] = cid_tree_level_map

                        # For hierarchy level, we'll use 'MIXED' to indicate varied levels
                        # Each CID will use its own level when saving
                        assessment_info['hierarchy_level'] = 'MIXED_CID_LEVELS'

                        # Re-validate with expanded CIDs (they should all be valid CIDs now)
                        validation = self.data_service.validate_identifiers_flexible(
                            expanded_cids,
                            detected_hierarchy,
                            'CID'  # Generic CID level for validation
                        )

                        # Update cache
                        st.session_state[extraction_cache_key] = {
                            'assessment_info': assessment_info,
                            'validation': validation,
                            'detected_hierarchy': detected_hierarchy
                        }
                    else:
                        # Show confirmation buttons
                        st.warning(f"""
                        You entered **{len(pl_detection['pl_codes'])} Product Line code(s)** which will be expanded to **{total_cids} individual CID assessments**.

                        Each CID will receive the same KPI values from this Excel file.
                        """)

                        col1, col2 = st.columns(2)
                        with col1:
                            if st.button(f"✅ Yes, create {total_cids} CID assessments", key=f"expand_pl_{file_key_suffix}", type="primary"):
                                # Collect all CIDs from all PL codes
                                expanded_cids = []
                                for pl_code, pl_info in pl_detection['pl_codes'].items():
                                    expanded_cids.extend(pl_info['cids'])
                                # Add any actual CIDs that were also in the list
                                expanded_cids.extend(pl_detection['actual_cids'])
                                # Remove duplicates while preserving order
                                expanded_cids = list(dict.fromkeys(expanded_cids))

                                st.session_state[pl_expansion_key] = True
                                st.session_state[pl_expanded_cids_key] = expanded_cids
                                st.rerun()

                        with col2:
                            if st.button("❌ Cancel", key=f"cancel_pl_{file_key_suffix}"):
                                st.warning("Upload cancelled. Please enter individual CID codes instead of Product Line codes.")
                                return {}

                        # Don't proceed until user confirms
                        return {}

            # Handle unverified identifiers
            if validation['unverified']:
                logger.warning(f"Unverified identifiers found in Excel",
                             unverified_count=len(validation['unverified']),
                             unverified_ids=', '.join(validation['unverified'][:10]))

                # Check if ALL identifiers are unverified - likely wrong hierarchy mode
                all_unverified = len(validation['verified']) == 0 and len(validation['unverified']) > 0

                # Get the hierarchy that was auto-detected from the file
                original_detected_hierarchy = self._detect_hierarchy_type(workbook)
                wrong_hierarchy = all_unverified and original_detected_hierarchy and original_detected_hierarchy != detected_hierarchy

                if wrong_hierarchy:
                    st.error(f"""
                    🚨 **All identifiers are unverified - Wrong hierarchy mode?**

                    Excel file was detected as **{original_detected_hierarchy}** but validated against **{detected_hierarchy}**.

                    **This usually means you're using the wrong hierarchy mode.**
                    """)

                    col1, col2 = st.columns(2)
                    with col1:
                        if st.button(f"🔄 Switch to {original_detected_hierarchy} and retry", key=f"switch_hierarchy_{file_key_suffix}"):
                            # Clear the wrong decision cache
                            if decision_key in st.session_state:
                                del st.session_state[decision_key]
                            # Clear extraction cache to force re-extraction
                            if extraction_cache_key in st.session_state:
                                del st.session_state[extraction_cache_key]
                            # Switch hierarchy
                            st.session_state.hierarchy_model = original_detected_hierarchy
                            st.rerun()

                    with col2:
                        st.info("**Or proceed below** to create assessments with unverified identifiers (not recommended).")
                else:
                    st.warning(f"⚠️ **{len(validation['unverified'])} identifier(s) not found in dimension table**")

                st.write(f"**Hierarchy Level**: {assessment_info.get('hierarchy_level')}")

                # Show list of unverified identifiers
                if len(validation['unverified']) <= 10:
                    st.write(f"**Missing identifiers**: {', '.join(validation['unverified'])}")
                else:
                    st.write(f"**Missing identifiers**: {', '.join(validation['unverified'][:10])} and {len(validation['unverified'])-10} more...")

                # Expandable section with helpful information
                with st.expander("ℹ️ Why might identifiers be missing?"):
                    st.write("""
                    **Common reasons for missing identifiers:**
                    - New products not yet synced from master data system
                    - Products in development or testing phase
                    - Data sync delays (usually resolved within 24 hours)
                    - Typos or incorrect identifiers
                    - Products from different hierarchy level than expected

                    **What happens if you proceed:**
                    - Assessments will be created and flagged for admin review
                    - You can complete the assessment data
                    - Identifiers will be auto-verified when they appear in master data
                    - Admins will be notified for manual review if needed
                    """)

                # REQUIRED: Division selection for unverified identifiers (show BEFORE checkbox)
                # Note: file_key_suffix is already defined above for cache key
                st.markdown("### 📍 Required Information for Unverified Identifiers")
                st.info("⚠️ Since these identifiers are not in master data, please provide division information for RLS validation.")

                # Get allowed divisions from user scope
                allowed_scope = self.data_service.get_allowed_scope()
                allowed_divisions = sorted(allowed_scope['DIVISION'].unique().tolist())

                # Check if user already confirmed (stored in session state to persist across reruns)
                confirmation_key = f"unverified_confirmed_{file_key_suffix}"

                # Use form to prevent rerun on dropdown change (only rerun on submit)
                with st.form(key=f"unverified_identifiers_form_{file_key_suffix}"):
                    excel_upload_division = st.selectbox(
                        "Division* (required for unverified identifiers)",
                        options=allowed_divisions,
                        help="Select the division these unverified identifiers belong to. This is required for validation and RLS filtering."
                    )

                    # Hierarchy level dropdown for unverified identifiers
                    from config import GPID_HIERARCHY_LEVELS, CID_HIERARCHY_LEVELS

                    # Determine hierarchy options based on detected hierarchy model
                    if detected_hierarchy == "Product Line (GPID)":
                        hierarchy_options = list(GPID_HIERARCHY_LEVELS.keys())
                        default_level = hierarchy_options[-1]  # GP ID (deepest)
                    else:  # Offering Tree (CID)
                        hierarchy_options = CID_HIERARCHY_LEVELS
                        default_level = hierarchy_options[-1]  # CID Level 8 (deepest)

                    # Get the current detected level from assessment_info
                    detected_level = assessment_info.get('hierarchy_level')
                    default_index = hierarchy_options.index(detected_level) if detected_level in hierarchy_options else len(hierarchy_options) - 1

                    excel_upload_hierarchy_level = st.selectbox(
                        "Hierarchy Level* (required for unverified identifiers)",
                        options=hierarchy_options,
                        index=default_index,
                        help=f"Select the hierarchy level for these identifiers. Auto-detected as '{detected_level}' but you can override if needed."
                    )

                    # Submit button that looks like a checkbox instruction
                    st.markdown(f"**☑️ Ready to proceed with {len(validation['unverified'])} unverified identifier(s)?**")
                    st.caption("(assessments will be flagged for admin review)")
                    proceed_button_clicked = st.form_submit_button(
                        "✅ Proceed with Upload",
                        type="primary",
                        help="Click to create assessments even though identifiers are not found in dimension table"
                    )

                # Store confirmation in session state when button is clicked
                if proceed_button_clicked and excel_upload_division and excel_upload_hierarchy_level:
                    st.session_state[confirmation_key] = {
                        'confirmed': True,
                        'division': excel_upload_division,
                        'hierarchy_level': excel_upload_hierarchy_level
                    }

                # Check if user has confirmed (either just now or previously)
                proceed_with_unverified = confirmation_key in st.session_state and st.session_state[confirmation_key].get('confirmed', False)
                if proceed_with_unverified:
                    excel_upload_division = st.session_state[confirmation_key]['division']
                    excel_upload_hierarchy_level_override = st.session_state[confirmation_key].get('hierarchy_level')

                if not excel_upload_division or not excel_upload_hierarchy_level_override:
                    st.warning("⚠️ Division and hierarchy level selection are required to proceed with unverified identifiers")

                # Admin debug: Show UI state before decision
                if is_admin:
                    st.write(f"🔧 [DEBUG] UI state:")
                    st.write(f"  - Division selected: `{excel_upload_division}`")
                    st.write(f"  - Hierarchy level override: `{excel_upload_hierarchy_level_override}`")
                    st.write(f"  - Checkbox checked: {proceed_with_unverified}")
                    st.write(f"  - Has verified identifiers: {bool(validation['verified'])}")

                # Check conditions but don't stop - let UI render, just return {} if not ready
                # This is the same pattern as manual entry in sidebar.py

                # ALWAYS require proceed button for unverified identifiers (even if there are verified ones)
                if not proceed_with_unverified:
                    if validation['verified']:
                        # Mixed case: some verified, some unverified
                        st.warning(f"⚠️ **Upload blocked**: Found {len(validation['verified'])} verified and {len(validation['unverified'])} unverified identifiers.")
                        st.info("**Action required**: Please select division, hierarchy level, and click '✅ Proceed with Upload' button above to continue.")
                    else:
                        # All unverified
                        st.warning("⚠️ **Upload blocked**: No verified identifiers found.")
                        st.info("**Action required**: Please select division, hierarchy level, and click '✅ Proceed with Upload' button above to continue.")
                    if is_admin:
                        st.write(f"🔧 [DEBUG] Returning empty result (waiting for proceed button)")
                    return {}  # Return empty, UI stays visible

                if proceed_with_unverified and (not excel_upload_division or not excel_upload_hierarchy_level_override):
                    st.error("⚠️ **Upload blocked**: Please select both division and hierarchy level from the dropdowns above.")
                    if is_admin:
                        st.write(f"🔧 [DEBUG] Returning empty result (waiting for division/hierarchy level selection)")
                    return {}  # Return empty, UI stays visible

            # Store unverified info in assessment_info for later use
            assessment_info['has_unverified'] = bool(validation['unverified'])
            assessment_info['unverified_identifiers'] = validation['unverified']
            assessment_info['proceed_with_unverified'] = proceed_with_unverified
            assessment_info['excel_upload_division'] = excel_upload_division  # Store division for skeleton creation

            # Override hierarchy level if user selected a different level
            if excel_upload_hierarchy_level_override:
                assessment_info['hierarchy_level'] = excel_upload_hierarchy_level_override

            # Admin debug: Show successful extraction before proceeding
            if is_admin:
                st.write(f"🔧 [DEBUG] ✅ All conditions met, proceeding with extraction")
                st.write(f"  - Hierarchy: {detected_hierarchy}")
                st.write(f"  - Level: {assessment_info.get('hierarchy_level')}")
                st.write(f"  - Level override applied: {excel_upload_hierarchy_level_override}")
                st.write(f"  - Total identifiers: {len(assessment_info.get('identifiers', []))}")
                st.write(f"  - Division for unverified: `{excel_upload_division}`")
            
            # Step 5: Check RLS permissions (only for verified identifiers)
            allowed, blocked = self.data_service.check_rls_permission(
                validation['verified'],
                detected_hierarchy,
                validation['details']
            )

            # Handle partial RLS blocking - proceed with allowed identifiers
            if blocked:
                logger.warning(f"RLS blocked identifiers from Excel upload", blocked_count=len(blocked), blocked_ids=', '.join(blocked[:10]))
                if len(blocked) <= 10:
                    st.warning(f"⚠️ RLS blocked {len(blocked)} identifier(s): {', '.join(blocked)}")
                else:
                    st.warning(f"⚠️ RLS blocked {len(blocked)} identifier(s): {', '.join(blocked[:10])} and {len(blocked)-10} more...")

                # Show helpful message about permissions
                if allowed:
                    # Some identifiers are allowed - partial upload
                    st.info(f"✅ **Proceeding with {len(allowed)} allowed identifier(s):** {', '.join(allowed[:5])}" +
                           (f" and {len(allowed)-5} more..." if len(allowed) > 5 else ""))
                    st.info(f"💡 **Note:** {len(blocked)} identifier(s) will be skipped due to RLS permissions. " +
                           "Contact your administrator if you need access to these.")
                else:
                    # No identifiers allowed - full block
                    st.info(f"💡 **Tip:** You don't have permission to access any of the {len(blocked)} identifier(s). " +
                           "Contact your administrator if you need access.")

            # Only block upload if we had verified identifiers but none were allowed
            # Don't block unverified-only uploads (validation['verified'] would be empty)
            if validation['verified'] and not allowed:
                logger.error(f"No identifiers within user permission scope from Excel - all blocked by RLS",
                           total_found=len(validation['verified']), blocked_count=len(blocked))
                st.error(f"❌ **No identifiers within your permission scope**")
                st.error(f"   Found {len(validation['verified'])} identifier(s), but all are blocked by RLS permissions.")
                st.info(f"💡 **What to do:**\n" +
                       f"   • Contact your administrator to request access to these identifiers\n" +
                       f"   • Or use an Excel file with identifiers you have permission to access")
                return {}
            
            # Step 6: Extract KPI data
            kpi_data = self._extract_kpi_data(workbook)

            logger.log_excel_upload(
                filename=file.name if hasattr(file, 'name') else 'unknown',
                identifier=', '.join(allowed[:3]) + ('...' if len(allowed) > 3 else ''),
                success=True,
                count=len(allowed)
            )

            # Combine allowed (verified+RLS passed) and unverified identifiers
            all_identifiers = allowed + validation['unverified']

            # Admin debug: Show combined identifier count
            if is_admin:
                st.write(f"🔧 [DEBUG] Combined identifiers for return:")
                st.write(f"  - Allowed (verified+RLS): {len(allowed)}")
                st.write(f"  - Unverified: {len(validation['unverified'])}")
                st.write(f"  - Total in return dict: {len(all_identifiers)}")
                st.write(f"  - Identifiers: {all_identifiers}")

            return {
                'hierarchy_model': detected_hierarchy,
                'hierarchy_level': assessment_info.get('hierarchy_level'),
                'assessment_type': assessment_info.get('type'),
                'identifiers': all_identifiers,  # Include both verified AND unverified
                'kpi_data': kpi_data,
                'validation': validation,
                # Identifier tracking info
                'has_unverified': assessment_info.get('has_unverified', False),
                'unverified_identifiers': assessment_info.get('unverified_identifiers', []),
                'identifier_source': 'EXCEL_IMPORT' if assessment_info.get('has_unverified', False) else 'VERIFIED',
                'excel_upload_division': assessment_info.get('excel_upload_division'),  # Division for unverified identifiers
                # PL code expansion info (for CID mode)
                'pl_codes_expanded': assessment_info.get('pl_codes_expanded', False),
                'original_pl_codes': assessment_info.get('original_pl_codes', []),
                'cid_tree_level_map': assessment_info.get('cid_tree_level_map', {})
            }
            
        except Exception as e:
            logger.error(f"Excel extraction failed", exception=e, file=file.name if hasattr(file, 'name') else 'unknown')
            st.error(f"Excel extraction failed: {str(e)}")
            return {}
    
    def _detect_hierarchy_type(self, workbook) -> Optional[str]:
        """
        Auto-detect whether Excel contains CIDs or GPIDs
        Improved logic with better priority handling
        """
        try:
            if 'AssessmentType' not in workbook.sheetnames:
                return "Product Line (GPID)"  # Default

            sheet = workbook['AssessmentType']

            # Check C31 for first identifier
            c31_value = sheet['C31'].value
            if c31_value:
                c31_str = str(c31_value).strip()

                # Test both CID and GPID
                cid_valid = self._test_cid(c31_str)
                gpid_valid = self._test_gpid(c31_str)

                if cid_valid and not gpid_valid:
                    st.info(f"✅ Detected CID identifier: {c31_str}")
                    return "Offering Tree (CID)"
                elif gpid_valid and not cid_valid:
                    st.info(f"✅ Detected GPID identifier: {c31_str}")
                    return "Product Line (GPID)"
                elif gpid_valid and cid_valid:
                    st.warning(f"⚠️ Ambiguous identifier: {c31_str} exists in both hierarchies")
                    # Continue to hierarchy tests for disambiguation

            # Check G31-G40 for hierarchy identifiers (more specific test)
            g_values = []
            for row in range(31, 41):
                g_value = sheet[f'G{row}'].value
                if g_value:
                    g_values.append(str(g_value).strip())

            if g_values:
                test_value = g_values[0]

                # Debug mode output
                if st.session_state.get('debug_mode', False):
                    st.info(f"🔍 Testing hierarchy value: {test_value}")

                # ENHANCED: Check for common GPID patterns FIRST
                if len(test_value) == 4 and test_value.isdigit():
                    if st.session_state.get('debug_mode', False):
                        st.info(f"✅ 4-digit numeric pattern detected: {test_value} - assuming GPID Product Group")
                    return "Product Line (GPID)"

                # Test hierarchy patterns with improved specificity
                gpid_specific = self._test_gpid_specific_hierarchy(test_value)
                cid_specific = self._test_cid_specific_hierarchy(test_value)

                if st.session_state.get('debug_mode', False):
                    st.info(f"Debug: GPID specific test = {gpid_specific}, CID specific test = {cid_specific}")

                if gpid_specific and not cid_specific:
                    st.info(f"✅ Detected GPID hierarchy (specific): {test_value}")
                    return "Product Line (GPID)"
                elif cid_specific and not gpid_specific:
                    st.info(f"✅ Detected CID hierarchy (specific): {test_value}")
                    return "Offering Tree (CID)"
                elif gpid_specific and cid_specific:
                    # Both match - prefer GPID for G31 context (G column typically contains GPID hierarchy)
                    st.warning(f"⚠️ Value {test_value} found in both hierarchies - preferring GPID for G-column context")
                    return "Product Line (GPID)"
                else:
                    # Neither specific test worked, try less specific
                    gpid_hier = self._test_gpid_hierarchy(test_value)
                    cid_hier = self._test_cid_hierarchy(test_value)

                    if st.session_state.get('debug_mode', False):
                        st.info(f"Debug: GPID general test = {gpid_hier}, CID general test = {cid_hier}")

                    # For G-column values, strongly prefer GPID
                    if gpid_hier:
                        st.info(f"✅ G-column value found in GPID hierarchy: {test_value}")
                        return "Product Line (GPID)"
                    elif cid_hier:
                        st.info(f"⚠️ G-column value found only in CID hierarchy: {test_value}")
                        return "Offering Tree (CID)"

            # If no clear detection, default to GPID (most common)
            st.warning("⚠️ Could not clearly determine hierarchy type, defaulting to GPID")
            return "Product Line (GPID)"

        except Exception as e:
            st.error(f"Error detecting hierarchy: {str(e)}")
            return "Product Line (GPID)"  # Safe default
    
    def _test_cid(self, value: str) -> bool:
        """Test if value is a valid CID"""
        query = f"""
        SELECT COUNT(*) as CNT
        FROM {self.data_service.cid_dimension_view}
        WHERE CID = ?
        """
        try:
            result = self.data_service.session.sql(query, [value]).to_pandas()
            return result.iloc[0]['CNT'] > 0
        except Exception as e:
            import logging
            logging.error(f"Error testing CID value '{value}': {e}")
            return False

    def _test_gpid(self, value: str) -> bool:
        """Test if value is a valid GPID"""
        query = f"""
        SELECT COUNT(*) as CNT
        FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
        WHERE "GP ID" = ?
        """
        try:
            result = self.data_service.session.sql(query, [value]).to_pandas()
            return result.iloc[0]['CNT'] > 0
        except Exception as e:
            import logging
            logging.error(f"Error testing GPID value '{value}': {e}")
            return False

    def _test_cid_hierarchy(self, value: str) -> bool:
        """Test if value matches any level in CID hierarchy (8 CID levels + Product Line codes)"""
        # Check CID levels AND Product Line codes within CID hierarchy
        # CID hierarchy also contains PL1, PL2, PL3 codes (CID_PL1_CODE, CID_PL2_CODE, CID_PL3_CODE)
        query = f"""
        SELECT COUNT(*) as CNT
        FROM {self.data_service.cid_dimension_view}
        WHERE CID_LEVEL_1 = ?
           OR CID_LEVEL_2 = ?
           OR CID_LEVEL_3 = ?
           OR CID_LEVEL_4 = ?
           OR CID_LEVEL_5 = ?
           OR CID_LEVEL_6 = ?
           OR CID_LEVEL_7 = ?
           OR CID_LEVEL_8 = ?
           OR CID_PL1_CODE = ?
           OR CID_PL2_CODE = ?
           OR CID_PL3_CODE = ?
        """
        try:
            result = self.data_service.session.sql(query, [value] * 11).to_pandas()
            return result.iloc[0]['CNT'] > 0
        except Exception as e:
            import logging
            logging.error(f"Error testing CID hierarchy for '{value}': {e}")
            return False

    def _test_gpid_hierarchy(self, value: str) -> bool:
        """Test if value matches GPID hierarchy"""
        query = f"""
        SELECT COUNT(*) as CNT
        FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
        WHERE "Product Group" LIKE ? || '%'
           OR "Product Line 1 Code" = ?
           OR "Product Line 2 Code" = ?
           OR "Product Line 3 Code" = ?
        """
        try:
            result = self.data_service.session.sql(query, [value] * 4).to_pandas()
            return result.iloc[0]['CNT'] > 0
        except Exception as e:
            import logging
            logging.error(f"Error testing GPID hierarchy for '{value}': {e}")
            return False

    def _test_gpid_specific_hierarchy(self, value: str) -> bool:
        """Test if value matches GPID hierarchy with high specificity"""
        # For Product Group codes, check if any Product Group starts with this value
        query = f"""
        SELECT COUNT(*) as CNT
        FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
        WHERE "Product Group" LIKE ? || '%'
        OR "Product Group" = ?
        """
        try:
            result = self.data_service.session.sql(query, [value, value]).to_pandas()
            return result.iloc[0]['CNT'] > 0
        except Exception as e:
            import logging
            logging.error(f"Error testing GPID specific hierarchy for '{value}': {e}")
            return False

    def _test_cid_specific_hierarchy(self, value: str) -> bool:
        """Test if value matches CID hierarchy with high specificity (8 CID levels + Product Line codes)"""
        # Test for exact matches in any CID level column or Product Line code columns
        query = f"""
        SELECT COUNT(*) as CNT
        FROM {self.data_service.cid_dimension_view}
        WHERE CID_LEVEL_1 = ?
           OR CID_LEVEL_2 = ?
           OR CID_LEVEL_3 = ?
           OR CID_LEVEL_4 = ?
           OR CID_LEVEL_5 = ?
           OR CID_LEVEL_6 = ?
           OR CID_LEVEL_7 = ?
           OR CID_LEVEL_8 = ?
           OR CID_PL1_CODE = ?
           OR CID_PL2_CODE = ?
           OR CID_PL3_CODE = ?
        """
        try:
            result = self.data_service.session.sql(query, [value] * 11).to_pandas()
            return result.iloc[0]['CNT'] > 0
        except Exception as e:
            import logging
            logging.error(f"Error testing CID specific hierarchy for '{value}': {e}")
            return False
    
    def _extract_assessment_info(self, workbook, hierarchy_model: str) -> Dict[str, Any]:
        """Extract assessment type and identifiers"""
        # Check if AssessmentType sheet exists
        if 'AssessmentType' not in workbook.sheetnames:
            available_sheets = ", ".join(workbook.sheetnames)
            raise ValueError(
                f"Excel file is missing required 'AssessmentType' worksheet.\n\n"
                f"Available worksheets in this file: {available_sheets}\n\n"
                f"Please ensure you are using the correct Circularity Assessment Excel template. "
                f"You can download the latest template from the Data Input tab."
            )

        sheet = workbook['AssessmentType']
        
        # Read assessment type from C28
        assessment_type = sheet['C28'].value
        if assessment_type:
            assessment_type = str(assessment_type).strip().lower()
        else:
            assessment_type = 'item level'  # Default
        
        if assessment_type == 'item level':
            # Extract from C31+ (item list column)
            identifiers = []
            detected_level = None
            row = 31
            column = 'C'  # Default: item list column

            # Check if C31 has data, if not check G31 (common mistake: user put data in wrong column)
            first_cell_c = sheet['C31'].value
            first_cell_g = sheet['G31'].value

            if not first_cell_c and first_cell_g:
                # Data is in G column (product family) but user selected "item level"
                st.warning(f"""
                ⚠️ **Assessment Type Mismatch Detected**

                You selected "**Item level**" as assessment type, but entered data in the "**Insert product family**" column (column G).

                **Expected:** Data in "Insert item list" column (column C)
                **Found:** Data in "Insert product family" column (column G)

                **Proceeding with extraction from column G...**

                💡 **Tip:** For item level assessments, use the left column ("Insert item list") to avoid this warning.
                """)
                column = 'G'
            elif not first_cell_c and not first_cell_g:
                # Neither column has data
                st.error(f"""
                ❌ **No data found in either column**

                Assessment type is "**Item level**" but no data found in:
                - Column C (Insert item list) starting at row 31
                - Column G (Insert product family) starting at row 31

                Please check your Excel file:
                1. Go to "AssessmentType" sheet
                2. Enter identifiers starting at row 31
                3. Use column C for item level assessments, or column G for product family assessments
                """)
                return None

            # Scan up to 3000 rows (supports up to 3000 items)
            # Performance: Stops immediately when empty row found, so no impact for smaller files
            # OPTIMIZATION: Extract all identifiers first, validate in batch later
            while row < 3031:
                cell_value = sheet[f'{column}{row}'].value
                if cell_value:
                    identifier = str(cell_value).strip()
                    identifiers.append(identifier)
                    row += 1
                else:
                    # DEBUG: Show why extraction stopped
                    st.warning(f"⚠️ **Extraction stopped at row {row}** (extracted {len(identifiers)} items so far)")
                    st.info(f"🔍 Cell {column}{row} value: `{repr(cell_value)}` (type: {type(cell_value).__name__})")
                    st.info(f"💡 If this is unexpected, check your Excel file at row {row}, column {column} for empty cells, formulas returning blank, or formatting issues")
                    break

            # BATCH VALIDATION: Detect hierarchy level from ALL identifiers
            # Check all identifiers to handle cases where verified ones are in the middle
            # Also handles PL codes (which are not CIDs) - try until we find an actual CID
            if identifiers and not detected_level:
                if hierarchy_model == "Offering Tree (CID)":
                    # Try each identifier until we find one that's an actual CID
                    # (PL codes like 210635 won't be found as CID, but actual CIDs will)
                    for identifier in identifiers:
                        detection_result = self.data_service.detect_cid_hierarchy_level(identifier)
                        if detection_result['found']:
                            detected_level = detection_result['detected_level']
                            st.info(f"✅ Auto-detected level: **{detected_level}** from identifier `{identifier}` (confidence: {detection_result['confidence']})")
                            breadcrumb = detection_result.get('breadcrumb')
                            if breadcrumb:
                                with st.expander("📍 Show hierarchy path"):
                                    st.code(breadcrumb, language=None)
                            break  # Found a valid CID, stop searching

                    # If no CID found in main detection, try fallback query for first identifier
                    if not detected_level:
                        try:
                            level_query = f"""
                            SELECT CID_TREE_LEVEL
                            FROM PERSISTENT_CIRCULARITY.V_CID_DIMENSION
                            WHERE CID = ?
                            LIMIT 1
                            """
                            level_result = self.data_service.session.sql(level_query, [identifiers[0]]).to_pandas()
                            if not level_result.empty and level_result['CID_TREE_LEVEL'].iloc[0] is not None:
                                tree_level = int(level_result['CID_TREE_LEVEL'].iloc[0])
                                detected_level = f"CID Level {tree_level - 1}"
                                st.info(f"✅ CID validated in master data: **{detected_level}**")
                            else:
                                st.warning(f"⚠️ No actual CID found among identifiers (may contain only PL codes). Will use fallback level.")
                        except Exception as e:
                            st.warning(f"⚠️ Could not detect level. Error: {str(e)}")
                else:
                    # Detect GPID hierarchy level from ALL identifiers (handles mixed verified/unverified)
                    detected_level = self._determine_gpid_level_batch(identifiers)
                    if detected_level:
                        st.info(f"✅ Detected level: {detected_level}")

            # Fallback to deepest level if detection failed
            if not detected_level:
                if hierarchy_model == "Offering Tree (CID)":
                    from config import CID_HIERARCHY_LEVELS
                    detected_level = CID_HIERARCHY_LEVELS[-1]  # CID Level 8
                else:
                    detected_level = 'GP ID'

            return {
                'type': 'item_level',
                'hierarchy_level': detected_level,
                'identifiers': identifiers
            }
        
        elif assessment_type == 'product family':
            # Extract from G31+ (product family column)
            families = []
            detected_level = None
            row = 31
            column = 'G'  # Default: product family column

            # Check if G31 has data, if not check C31 (common mistake: user put data in wrong column)
            first_cell_g = sheet['G31'].value
            first_cell_c = sheet['C31'].value

            if not first_cell_g and first_cell_c:
                # Data is in C column (item list) but user selected "product family"
                st.warning(f"""
                ⚠️ **Assessment Type Mismatch Detected**

                You selected "**Product family**" as assessment type, but entered data in the "**Insert item list**" column (column C).

                **Expected:** Data in "Insert product family" column (column G)
                **Found:** Data in "Insert item list" column (column C)

                **Proceeding with extraction from column C...**

                💡 **Tip:** For product family assessments, use the right column ("Insert product family") to avoid this warning.
                """)
                column = 'C'
            elif not first_cell_g and not first_cell_c:
                # Neither column has data
                st.error(f"""
                ❌ **No data found in either column**

                Assessment type is "**Product family**" but no data found in:
                - Column G (Insert product family) starting at row 31
                - Column C (Insert item list) starting at row 31

                Please check your Excel file:
                1. Go to "AssessmentType" sheet
                2. Enter identifiers starting at row 31
                3. Use column G for product family assessments, or column C for item level assessments
                """)
                return None

            # Scan up to 3000 rows (supports up to 3000 families)
            # Performance: Stops immediately when empty row found, so no impact for smaller files
            # OPTIMIZATION: Extract all families first, validate in batch later
            while row < 3031:
                cell_value = sheet[f'{column}{row}'].value
                if cell_value:
                    family = str(cell_value).strip()
                    families.append(family)
                    row += 1
                else:
                    # DEBUG: Show why extraction stopped
                    st.warning(f"⚠️ **Extraction stopped at row {row}** (extracted {len(families)} families so far)")
                    st.info(f"🔍 Cell {column}{row} value: `{repr(cell_value)}` (type: {type(cell_value).__name__})")
                    st.info(f"💡 If this is unexpected, check your Excel file at row {row}, column {column} for empty cells, formulas returning blank, or formatting issues")
                    break

            # BATCH VALIDATION: Detect hierarchy level from ALL families
            # Check all families to handle cases where verified ones are in the middle
            # Also handles PL codes (which are not CIDs) - try until we find an actual CID
            if families and not detected_level:
                if hierarchy_model == "Offering Tree (CID)":
                    # Try each identifier until we find one that's an actual CID
                    # (PL codes like 210635 won't be found as CID, but actual CIDs will)
                    for family in families:
                        detection_result = self.data_service.detect_cid_hierarchy_level(family)
                        if detection_result['found']:
                            detected_level = detection_result['detected_level']
                            st.info(f"✅ Auto-detected level: **{detected_level}** from identifier `{family}` (confidence: {detection_result['confidence']})")
                            breadcrumb = detection_result.get('breadcrumb')
                            if breadcrumb:
                                with st.expander("📍 Show hierarchy path"):
                                    st.code(breadcrumb, language=None)
                            break  # Found a valid CID, stop searching

                    # If no CID found, try legacy detection method on first identifier
                    if not detected_level:
                        detected_level = self._determine_cid_level(families[0])
                else:
                    # Detect GPID hierarchy level from ALL families (handles mixed verified/unverified)
                    detected_level = self._determine_gpid_level_batch(families)
                    if detected_level:
                        st.info(f"✅ Detected level: {detected_level}")

            # Fallback to deepest level if detection failed
            if not detected_level:
                if hierarchy_model == "Offering Tree (CID)":
                    from config import CID_HIERARCHY_LEVELS
                    detected_level = CID_HIERARCHY_LEVELS[-1]  # CID Level 8
                else:
                    detected_level = 'GP ID'

            return {
                'type': 'product_family',
                'hierarchy_level': detected_level,
                'identifiers': families
            }
        
        return None
    
    def _determine_cid_level_batch(self, identifiers: List[str]) -> Optional[str]:
        """
        Batch determine CID hierarchy level for multiple identifiers
        Checks all identifiers at once for better performance
        """
        if not identifiers:
            return None

        # Check levels in order - from specific to general
        from config import CID_HIERARCHY_LEVELS
        for level in CID_HIERARCHY_LEVELS:
            # Use CID dimension column mapping
            from config import CID_COLUMN_MAPPINGS
            column = CID_COLUMN_MAPPINGS["identifier"].get(level, 'CID')

            try:
                # Create placeholders for batch query
                placeholders = ','.join(['?'] * len(identifiers))
                query = f"""
                SELECT COUNT(*) as CNT
                FROM {self.data_service.cid_dimension_view}
                WHERE {column} IN ({placeholders})
                """
                result = self.data_service.session.sql(query, identifiers).to_pandas()
                if result.iloc[0]['CNT'] > 0:
                    # Found at least one identifier at this level
                    return level
            except Exception as e:
                import logging
                logging.warning(f"Error checking CID level {level} for batch: {e}")
                continue

        return None

    def _determine_cid_level(self, value: str) -> Optional[str]:
        """
        Determine CID hierarchy level by checking which level column contains this identifier

        Returns the level name (e.g., "CID Level 3") where this identifier appears
        """
        from config import CID_HIERARCHY_LEVELS

        # Check each level from highest (Level 1) to lowest (Level 8)
        for level in CID_HIERARCHY_LEVELS:
            col = self.data_service.cid_hierarchy.get(level)
            if not col:
                continue

            query = f"""
            SELECT COUNT(*) as CNT
            FROM {self.data_service.cid_dimension_view}
            WHERE {col} = ?
            """
            try:
                result = self.data_service.session.sql(query, [value]).to_pandas()
                if result.iloc[0]['CNT'] > 0:
                    return level
            except Exception as e:
                import logging
                logging.warning(f"Error checking CID level {level} for value '{value}': {e}")
                continue

        return None
    
    def _determine_gpid_level_batch(self, identifiers: List[str]) -> Optional[str]:
        """
        Batch determine GPID hierarchy level for multiple identifiers
        Checks all identifiers at once for better performance
        """
        if not identifiers:
            return None

        # Check levels in order - highest to lowest
        levels = ["Product Group", "Product Line 1", "Product Line 2", "Product Line 3", "GP ID"]

        for level in levels:
            column = self.data_service.gpid_dimension_hierarchy.get(level)
            if not column:
                continue

            try:
                # Create placeholders for batch query
                placeholders = ','.join(['?'] * len(identifiers))
                query = f"""
                SELECT COUNT(*) as CNT
                FROM {self.data_service.gpid_dimension_view}
                WHERE {column} IN ({placeholders})
                """
                result = self.data_service.session.sql(query, identifiers).to_pandas()
                if result.iloc[0]['CNT'] > 0:
                    # Found at least one identifier at this level
                    return level
            except Exception as e:
                import logging
                logging.warning(f"Error checking level {level} for batch: {e}")
                continue

        return None

    def _determine_gpid_level(self, value: str) -> Optional[str]:
        """Determine GPID hierarchy level with support for partial Product Group codes"""
        value = str(value).strip()

        # Special handling for 4-digit Product Group codes (like "3070")
        if len(value) == 4 and value.isdigit():
            # Check if this is a Product Group prefix
            column = self.data_service.gpid_hierarchy.get("Product Group")
            if column:
                try:
                    query = f"""
                    SELECT COUNT(*) as CNT
                    FROM {self.data_service.gpid_dimension_view}
                    WHERE {column} LIKE ? || '%'
                    """
                    result = self.data_service.session.sql(query, [value]).to_pandas()
                    if result.iloc[0]['CNT'] > 0:
                        st.success(f"Found Product Group codes starting with '{value}' - treating as Product Group level")
                        return "Product Group"
                except Exception as e:
                    st.warning(f"Error checking Product Group prefix: {e}")

        # Check levels in order - highest to lowest (exact matches)
        levels = ["Product Group", "Product Line 1", "Product Line 2", "Product Line 3", "GP ID"]

        for level in levels:
            # Use verify_identifier_exists for exact matches
            if self.data_service.verify_identifier_exists(value, level):
                st.success(f"Found exact match '{value}' in {level}")
                return level

        # Don't show error here - validation happens later in batch
        return None
    
    def _extract_kpi_data(self, workbook) -> Dict[str, Any]:
        """Extract KPI values from Excel (identical for both types)"""
        extracted = {}

        for tab, field_name, cell in self.field_mapping:
            try:
                if tab in workbook.sheetnames:
                    # Validate cell reference format
                    if not cell or cell == "TBD":
                        st.debug(f"Skipping {field_name}: cell reference '{cell}' not defined")
                        continue

                    value = workbook[tab][cell].value
                    if value is not None and value != "":
                        extracted[field_name] = value
            except Exception as e:
                st.warning(f"Could not extract {field_name} from {tab}!{cell}: {str(e)}")

        # Special handling: Extract parts list from "RR Calculation" sheet for recyclability_details
        if "RR Calculation" in workbook.sheetnames:
            try:
                parts_list = self._extract_parts_from_rr_calculation(workbook["RR Calculation"])
                if parts_list:
                    # Store as JSON string for database compatibility
                    import json
                    extracted['recyclability_details'] = json.dumps(parts_list)
                    logger.info(f"Extracted {len(parts_list)} parts from RR Calculation sheet")
            except Exception as e:
                logger.warning(f"Could not extract parts from RR Calculation sheet", exception=e)

        return extracted

    def _extract_parts_from_rr_calculation(self, sheet) -> List[Dict[str, Any]]:
        """
        Extract parts list from RR Calculation sheet

        Sheet structure:
        - Row 10: Headers ['Name of part', 'Mass [g]', 'Type of part', 'Material', 'Recycling rate [%]', 'Recylable mass  [g]']
        - Rows 11+: Part data

        Returns list of parts in format:
        {
            'name': str,
            'mass': float,
            'type': str,  # Internal format (e.g., "Parts_with_a_single_recyclable_material")
            'type_display': str,  # User-friendly format
            'material': str,
            'recycling_rate': float,
            'recyclable_mass': float
        }
        """
        parts = []

        # Map Excel part types to internal app format
        part_type_mapping = {
            'Recyclable_material': 'Parts_with_a_single_recyclable_material',
            'Selective_treatment': 'Parts_which_require_selective_treatment',
            'Separation_process': 'Parts_which_go_to_separation_process'
        }

        part_type_display_mapping = {
            'Recyclable_material': 'Parts with a single recyclable material',
            'Selective_treatment': 'Parts which require selective treatment',
            'Separation_process': 'Parts which go to separation process'
        }

        # Row 10 is header, parts start at row 11
        # Columns: A=Name(1), B=Mass(2), C=Type(3), D=Material(4), E=Rate(5), F=RecyclableMass(6)
        row_num = 11
        while row_num <= sheet.max_row:
            try:
                part_name = sheet.cell(row_num, 1).value  # Column A
                part_mass = sheet.cell(row_num, 2).value  # Column B
                part_type_excel = sheet.cell(row_num, 3).value  # Column C
                material = sheet.cell(row_num, 4).value  # Column D
                recycling_rate = sheet.cell(row_num, 5).value  # Column E
                recyclable_mass = sheet.cell(row_num, 6).value  # Column F

                # Stop if we hit a truly empty row (check key fields, not just name)
                # Part name is optional - mass and type are more critical
                if not part_mass and not material and not part_type_excel:
                    break

                # Skip row if no meaningful data (all values empty or zero)
                if not part_mass and not recyclable_mass:
                    row_num += 1
                    continue

                # Convert types to expected format
                part_type = part_type_mapping.get(part_type_excel, part_type_excel)
                part_type_display = part_type_display_mapping.get(part_type_excel, part_type_excel)

                # Convert numeric values
                try:
                    part_mass = float(part_mass) if part_mass else 0.0
                except (ValueError, TypeError):
                    part_mass = 0.0

                try:
                    recycling_rate = float(recycling_rate) if recycling_rate else 0.0
                except (ValueError, TypeError):
                    recycling_rate = 0.0

                try:
                    recyclable_mass = float(recyclable_mass) if recyclable_mass else 0.0
                except (ValueError, TypeError):
                    recyclable_mass = 0.0

                # Generate default name if empty
                if not part_name or str(part_name).strip() == "":
                    # Use material as name if available, otherwise generic name
                    if material:
                        part_name = f"{material} part"
                    else:
                        part_name = f"Part {row_num - 10}"  # Sequential numbering

                # Add part to list
                parts.append({
                    'name': str(part_name),
                    'mass': part_mass,
                    'type': part_type,
                    'type_display': part_type_display,
                    'material': str(material) if material else '',
                    'recycling_rate': recycling_rate,
                    'recyclable_mass': recyclable_mass
                })

                row_num += 1

            except Exception as e:
                logger.warning(f"Error extracting part at row {row_num}", exception=e)
                row_num += 1
                continue

        return parts

    def validate_excel_structure(self, file) -> Dict[str, Any]:
        """Validate Excel file structure"""
        try:
            workbook = load_workbook(filename=file, data_only=True)
            sheet_names = workbook.sheetnames
            
            required_tabs = set(tab for tab, _, _ in self.field_mapping)
            missing_tabs = required_tabs - set(sheet_names)
            
            return {
                'is_valid': len(missing_tabs) == 0,
                'missing_tabs': list(missing_tabs),
                'available_tabs': sheet_names
            }
        except Exception as e:
            return {
                'is_valid': False,
                'error': str(e)
            }
    
    def save_to_stage(self, file_content, filename: str,
                     identifier: str, hierarchy_level: str, division: str = None,
                     hierarchy_model: str = None) -> str:
        """Save Excel file to Snowflake stage for audit, organized by division"""
        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

            # Get division if not provided
            if not division:
                # Division not provided - need to look it up from dimension table
                # This should only happen for unverified identifiers
                logger.info(f"Division not provided for {identifier}, performing lookup from dimension table")
                try:
                    division = self._get_division_for_identifier(identifier, hierarchy_level)
                except Exception as e:
                    logger.warning(f"Could not determine division for {identifier}, using Unknown", exception=e)
                    division = "Unknown"
            else:
                # Division provided from validation - no lookup needed (performance optimization)
                logger.info(f"Using division from validation for {identifier}: {division}")

            # Extract just the abbreviation for folder (e.g., "ELSB Smart Buildings" → "ELSB")
            division_abbrev = division.split()[0] if division and ' ' in division else division
            division_folder = division_abbrev.replace('/', '_').replace('\\', '_')

            # New structure: division_abbrev/hierarchy_level/identifier/timestamp_filename
            # Example: ELSB/Product Line 3/31069/20250109_103045_file.xlsx
            stage_filename = f"{division_folder}/{hierarchy_level}/{identifier}/{timestamp}_{filename}"
            stage_path = f"@PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE/{stage_filename}"

            file_stream = io.BytesIO(file_content)
            self.data_service.session.file.put_stream(
                file_stream,
                stage_path,
                auto_compress=False,
                overwrite=True
            )

            # Insert audit record to T_CIRCULARITY_AUDIT for tracking
            try:
                username = st.session_state.get('username', 'Unknown')
                file_size = len(file_content)

                # Determine hierarchy model if not provided
                if not hierarchy_model:
                    hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')

                self.data_service.session.sql("""
                    INSERT INTO PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT (
                        UPLOADED_BY,
                        FILE_PATH,
                        IDENTIFIER,
                        HIERARCHY_LEVEL,
                        HIERARCHY_MODEL,
                        DIVISION,
                        STATUS
                    ) VALUES (?, ?, ?, ?, ?, ?, 'UPLOADED')
                """, [
                    username,
                    stage_path,
                    identifier,
                    hierarchy_level,
                    hierarchy_model,
                    division
                ]).collect()

                logger.info(f"Audit record created for stage upload",
                           filename=filename, identifier=identifier, stage_path=stage_path)
            except Exception as audit_error:
                # Don't fail the upload if audit insert fails, but show warning to admins
                logger.warning(f"Failed to create audit record, but file uploaded successfully",
                             exception=audit_error, stage_path=stage_path)

                # Show warning to admins only
                from config import get_system_admins_from_db, SYSTEM_ADMINS
                username = st.session_state.get('username', '').lower()
                if 'data_service' in st.session_state:
                    admins = get_system_admins_from_db(st.session_state.data_service.session)
                else:
                    admins = [admin.lower() for admin in SYSTEM_ADMINS]
                is_admin = username in admins
                if is_admin:
                    st.warning(f"⚠️ [ADMIN ONLY] Audit record failed to insert: {str(audit_error)}")

            # Silent success - return path without displaying message
            return stage_path

        except Exception as e:
            logger.error(f"Failed to save file to stage", exception=e, filename=filename, identifier=identifier)
            st.error(f"❌ Failed to save file to stage: {str(e)}")
            # Log additional debug info
            st.error(f"Stage path attempted: {stage_path if 'stage_path' in locals() else 'Not created'}")
            return None

    def batch_insert_audit_entries(self, identifiers: List[str], filename: str, stage_path: str,
                                   hierarchy_level: str, hierarchy_model: str, division: str = None) -> int:
        """
        Batch insert audit entries for multiple identifiers from same file upload.
        Uses optimized staging approach for large batches.

        Args:
            identifiers: List of identifiers from the upload
            filename: Original filename
            stage_path: Stage path where file was saved
            hierarchy_level: Hierarchy level (e.g., "GPID", "CID Level 5")
            hierarchy_model: Hierarchy model (e.g., "Product Line (GPID)")
            division: Division for the identifiers (optional, will be looked up in bulk if not provided)

        Returns:
            Number of audit entries successfully created
        """
        import time
        import pandas as pd

        # Debug: Check if method is called
        from config import get_system_admins_from_db, SYSTEM_ADMINS
        username = st.session_state.get('username', '').lower()
        if 'data_service' in st.session_state:
            admins = get_system_admins_from_db(st.session_state.data_service.session)
        else:
            admins = [admin.lower() for admin in SYSTEM_ADMINS]
        is_admin = username in admins

        if is_admin:
            st.info(f"🔧 [DEBUG] batch_insert_audit_entries called with {len(identifiers) if identifiers else 0} identifiers")

        if not identifiers:
            if is_admin:
                st.warning(f"⚠️ [DEBUG] No identifiers provided to batch_insert_audit_entries!")
            return 0

        try:
            start_time = time.time()
            upload_user = st.session_state.get('username', 'Unknown')

            if is_admin:
                st.info(f"🔧 [DEBUG] Starting optimized batch insert for {len(identifiers)} identifiers")
                st.info(f"🔧 [DEBUG] Division parameter: {division}")

            # STEP 1: Get divisions in bulk if not provided
            if division:
                # Single division for all identifiers
                identifier_divisions = {ident: division for ident in identifiers}
                if is_admin:
                    st.info(f"🔧 [DEBUG] Using provided division '{division}' for all identifiers")
            else:
                # Bulk lookup divisions from dimension tables
                if is_admin:
                    st.info(f"🔧 [DEBUG] Looking up divisions in bulk...")

                identifier_divisions = self._get_divisions_bulk(identifiers, hierarchy_level)

                if is_admin:
                    found_count = sum(1 for d in identifier_divisions.values() if d)
                    st.info(f"🔧 [DEBUG] Found divisions for {found_count}/{len(identifiers)} identifiers")

            # STEP 2: Prepare DataFrame for bulk insert
            prep_start = time.time()
            audit_rows = []
            for identifier in identifiers:
                audit_rows.append({
                    'UPLOADED_BY': upload_user,
                    'FILE_PATH': stage_path,
                    'IDENTIFIER': identifier,
                    'HIERARCHY_LEVEL': hierarchy_level,
                    'HIERARCHY_MODEL': hierarchy_model,
                    'DIVISION': identifier_divisions.get(identifier),
                    'STATUS': 'UPLOADED'
                })

            df = pd.DataFrame(audit_rows)
            prep_time = time.time() - prep_start

            if is_admin:
                st.info(f"🔧 [DEBUG] DataFrame prepared in {prep_time:.2f}s")

            # STEP 3: Use write_pandas for bulk insert (staging approach)
            temp_table_name = f"TEMP_AUDIT_STAGING_{int(time.time())}"
            upload_start = time.time()

            if is_admin:
                st.info(f"🔧 [DEBUG] Uploading to temp table...")

            self.data_service.session.write_pandas(
                df,
                temp_table_name,
                auto_create_table=True,
                overwrite=True,
                table_type="temporary"
            )

            upload_time = time.time() - upload_start
            if is_admin:
                st.info(f"🔧 [DEBUG] Upload complete in {upload_time:.2f}s")

            # STEP 4: INSERT...SELECT from temp table to audit table
            insert_start = time.time()

            insert_query = f"""
            INSERT INTO PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
                (UPLOADED_BY, FILE_PATH, IDENTIFIER, HIERARCHY_LEVEL, HIERARCHY_MODEL, DIVISION, STATUS)
            SELECT
                "UPLOADED_BY", "FILE_PATH", "IDENTIFIER", "HIERARCHY_LEVEL",
                "HIERARCHY_MODEL", "DIVISION", "STATUS"
            FROM {temp_table_name}
            """

            self.data_service.session.sql(insert_query).collect()
            insert_time = time.time() - insert_start

            # Clean up temp table
            try:
                self.data_service.session.sql(f"DROP TABLE IF EXISTS {temp_table_name}").collect()
            except Exception:
                pass

            total_time = time.time() - start_time

            if is_admin:
                st.success(f"✅ [DEBUG] Batch insert completed in {total_time:.1f}s ({len(identifiers)/total_time:.0f} rows/sec)")

            logger.info(f"Batch audit records created for stage upload",
                       filename=filename, identifier_count=len(identifiers), stage_path=stage_path)

            return len(identifiers)

        except Exception as audit_error:
            # Don't fail the upload if audit insert fails, but show warning to admins
            logger.warning(f"Failed to create batch audit records, but file uploaded successfully",
                         exception=audit_error, stage_path=stage_path, identifier_count=len(identifiers))

            if is_admin:
                st.warning(f"⚠️ [ADMIN ONLY] Batch audit records failed to insert: {str(audit_error)}")
                import traceback
                st.warning(f"⚠️ [ADMIN ONLY] Traceback: {traceback.format_exc()}")

            return 0

    def _get_divisions_bulk(self, identifiers: List[str], hierarchy_level: str) -> Dict[str, str]:
        """
        Get divisions for multiple identifiers in a single bulk query.

        Args:
            identifiers: List of identifiers to look up
            hierarchy_level: Hierarchy level to determine which dimension view to use

        Returns:
            Dictionary mapping identifier -> division
        """
        from config import CID_HIERARCHY_LEVELS

        if not identifiers:
            return {}

        try:
            is_cid = hierarchy_level in CID_HIERARCHY_LEVELS

            # Build placeholders for IN clause
            placeholders = ', '.join(['?' for _ in identifiers])

            if is_cid:
                # CID: Look up from CID dimension
                query = f"""
                SELECT "CID" AS IDENTIFIER,
                       SPLIT_PART("Division", ' ', 1) AS DIVISION
                FROM PERSISTENT_COMMON."Dimension Product Line GPID CID"
                WHERE "CID" IN ({placeholders})
                """
            else:
                # GPID: Look up from GPID dimension based on hierarchy level
                level_column_map = {
                    'GP ID': '"GP ID"',
                    'Product Group': '"Product Group"',
                    'Product Line 1': '"Product Line 1 Code"',
                    'Product Line 2': '"Product Line 2 Code"',
                    'Product Line 3': '"Product Line 3 Code"'
                }
                id_column = level_column_map.get(hierarchy_level, '"GP ID"')

                query = f"""
                SELECT {id_column} AS IDENTIFIER,
                       SPLIT_PART("Division", ' ', 1) AS DIVISION
                FROM PERSISTENT_COMMON."Dimension Product Line"
                WHERE {id_column} IN ({placeholders})
                """

            result = self.data_service.session.sql(query, identifiers).to_pandas()

            # Build dictionary
            division_map = {}
            for _, row in result.iterrows():
                if row['IDENTIFIER'] and row['DIVISION']:
                    division_map[row['IDENTIFIER']] = row['DIVISION']

            return division_map

        except Exception as e:
            logger.warning(f"Bulk division lookup failed, returning empty map", exception=e)
            return {}

    def _get_division_for_identifier(self, identifier: str, hierarchy_level: str) -> str:
        """Get division for a given identifier from dimension views (master data)"""
        try:
            # Import config for CID level checking
            from config import CID_HIERARCHY_LEVELS, get_system_admins_from_db, SYSTEM_ADMINS

            # Initialize debug info storage
            debug_info = {
                'identifier': identifier,
                'hierarchy_level': hierarchy_level,
                'step': 'start'
            }

            # Determine hierarchy type and column mappings
            is_cid = hierarchy_level in CID_HIERARCHY_LEVELS
            debug_info['hierarchy_type'] = 'CID' if is_cid else 'GPID'

            # Step 1: Check T_CIRCULARITY_ASSESSMENTS first (includes skeleton records)
            # This catches both existing assessments AND skeleton records for unverified identifiers
            if is_cid:
                # CID: Use CID hierarchy column mapping
                assessment_column = self.data_service.cid_hierarchy.get(hierarchy_level)
                if assessment_column:
                    assessment_column = f'"{assessment_column}"'  # Add quotes for SQL
            else:
                # GPID: Use GPID hierarchy column mapping
                assessment_column = self.data_service.gpid_hierarchy.get(hierarchy_level)

            debug_info['assessment_column'] = assessment_column
            debug_info['step'] = 'checking_assessment_table'

            if assessment_column:
                # Query assessment table for existing record (includes skeletons)
                assessment_query = f"""
                SELECT COALESCE(TEMP_DIVISION, "Division") AS DIVISION
                FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
                WHERE {assessment_column} = ?
                LIMIT 1
                """

                debug_info['assessment_query'] = assessment_query

                assessment_result = self.data_service.session.sql(assessment_query, [identifier]).to_pandas()

                debug_info['assessment_result_empty'] = assessment_result.empty
                debug_info['assessment_result_row_count'] = len(assessment_result)

                if not assessment_result.empty and 'DIVISION' in assessment_result.columns:
                    division = assessment_result['DIVISION'].iloc[0]
                    debug_info['assessment_division_raw'] = str(division)
                    debug_info['assessment_division_is_na'] = pd.isna(division)

                    if not pd.isna(division) and str(division).strip() != '':
                        # Extract 4-char division code (e.g., "MOSE Motion" -> "MOSE")
                        division_str = str(division).strip()
                        division_code = division_str.split()[0] if division_str else "Unknown"
                        debug_info['result'] = division_code
                        debug_info['source'] = 'assessment_table'

                        # Store debug info
                        if 'division_lookup_debug' not in st.session_state:
                            st.session_state.division_lookup_debug = []
                        st.session_state.division_lookup_debug.append(debug_info)

                        return division_code

            # Step 2: Fall back to dimension views (for verified identifiers not yet in assessments)
            debug_info['step'] = 'checking_dimension_view'

            if is_cid:
                dimension_view = "PERSISTENT_CIRCULARITY.V_CID_DIMENSION"
                dimension_column = "CID"  # Always query by primary CID column
                division_column = "CID_DEPARTMENT"
            else:
                dimension_view = "PERSISTENT_CIRCULARITY.V_GPID_DIMENSION"
                # Map hierarchy level to dimension view column names
                gpid_dimension_columns = {
                    "GP ID": "GP_ID",
                    "Product Group": "PRODUCT_GROUP",
                    "Product Line 1": "PL1_CODE",
                    "Product Line 2": "PL2_CODE",
                    "Product Line 3": "PL3_CODE"
                }
                dimension_column = gpid_dimension_columns.get(hierarchy_level)
                division_column = "DIVISION"

            debug_info['dimension_view'] = dimension_view
            debug_info['dimension_column'] = dimension_column
            debug_info['division_column'] = division_column

            if not dimension_column:
                logger.warning(f"No dimension column mapping for hierarchy level: {hierarchy_level}")
                debug_info['error'] = 'No dimension column mapping'
                debug_info['result'] = 'Unknown'

                if 'division_lookup_debug' not in st.session_state:
                    st.session_state.division_lookup_debug = []
                st.session_state.division_lookup_debug.append(debug_info)

                return "Unknown"

            # Query dimension view
            dimension_query = f"""
            SELECT {division_column}
            FROM {dimension_view}
            WHERE {dimension_column} = ?
            LIMIT 1
            """

            debug_info['dimension_query'] = dimension_query

            dimension_result = self.data_service.session.sql(dimension_query, [identifier]).to_pandas()

            debug_info['dimension_result_empty'] = dimension_result.empty
            debug_info['dimension_result_columns'] = list(dimension_result.columns) if not dimension_result.empty else []
            debug_info['dimension_result_row_count'] = len(dimension_result)

            if not dimension_result.empty and division_column in dimension_result.columns:
                division = dimension_result[division_column].iloc[0]
                debug_info['dimension_division_raw'] = str(division)
                debug_info['dimension_division_is_na'] = pd.isna(division)

                if pd.isna(division) or str(division).strip() == '':
                    debug_info['result'] = 'Unknown (NULL or empty in dimension view)'
                    debug_info['source'] = 'dimension_view'

                    if 'division_lookup_debug' not in st.session_state:
                        st.session_state.division_lookup_debug = []
                    st.session_state.division_lookup_debug.append(debug_info)

                    return "Unknown"

                # Extract 4-char division code
                division_str = str(division).strip()
                division_code = division_str.split()[0] if division_str else "Unknown"
                debug_info['result'] = division_code
                debug_info['source'] = 'dimension_view'

                if 'division_lookup_debug' not in st.session_state:
                    st.session_state.division_lookup_debug = []
                st.session_state.division_lookup_debug.append(debug_info)

                return division_code
            else:
                debug_info['result'] = f'Unknown (not found in assessment table or dimension view)'
                debug_info['source'] = 'not_found'

                if 'division_lookup_debug' not in st.session_state:
                    st.session_state.division_lookup_debug = []
                st.session_state.division_lookup_debug.append(debug_info)

                return "Unknown"

        except Exception as e:
            logger.warning(f"Could not determine division for identifier", identifier=identifier, exception=e)

            # Store debug info about exception
            debug_info = {
                'identifier': identifier,
                'hierarchy_level': hierarchy_level,
                'error': str(e),
                'result': 'Unknown (exception)'
            }
            if 'division_lookup_debug' not in st.session_state:
                st.session_state.division_lookup_debug = []
            st.session_state.division_lookup_debug.append(debug_info)

            return "Unknown"

    def check_existing_assessments(self, identifiers: List[str],
                              hierarchy_level: str,
                              hierarchy_model: str = "Product Line (GPID)") -> pd.DataFrame:
        """Check for existing assessments for given identifiers"""
        if not identifiers:
            return pd.DataFrame()
        
        try:
            # Determine which column to use
            if hierarchy_model == "Offering Tree (CID)":
                # CID columns from config don't have quotes, add them
                col_unquoted = self.data_service.cid_hierarchy.get(hierarchy_level)
                column = f'"{col_unquoted}"' if col_unquoted else None
            else:
                # GPID columns already have quotes
                column = self.data_service.gpid_hierarchy.get(hierarchy_level)

            if not column:
                return pd.DataFrame()
            
            # Create placeholders for SQL IN clause
            placeholders = ','.join(['?'] * len(identifiers))
            
            # FIX: Check for ANY existing records with matching HIERARCHY_MODEL
            # Don't filter by ASSESSMENT_STATUS since it might be null
            query = f"""
            SELECT 
                {column} as IDENTIFIER,
                COUNT(*) as RECORD_COUNT,
                MAX(ASSESSMENT_DATE) as LAST_UPDATED,
                MAX(ASSESSED_BY) as LAST_USER,
                MAX("KPIs_fulfilled") as KPIs_fulfilled,
                MAX("KPI_Ratio") as KPI_Ratio,
                MAX(ASSESSMENT_STATUS) as ASSESSMENT_STATUS
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
            WHERE {column} IN ({placeholders})
                AND HIERARCHY_MODEL = ?
            GROUP BY {column}
            """
            
            # Add hierarchy_model to parameters
            params = identifiers + [hierarchy_model]
            
            result = self.data_service.session.sql(query, params).to_pandas()
            return result
            
        except Exception as e:
            st.error(f"Error checking existing assessments: {str(e)}")
            return pd.DataFrame()
    
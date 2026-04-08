"""
Data Input Sub-tabs Module
Contains all category-specific data entry forms
"""

import streamlit as st
import pandas as pd
import json
import math
from datetime import datetime
from io import BytesIO
from SERVICES.logging_service import logger

from config import (
    RECYCLING_RATES, PART_TYPES, SUSTAINABLE_MATERIALS_DEFINITIONS,
    CERTIFICATION_SCHEMES, WASTE_INCLUSIONS, WASTE_EXCLUSIONS,
    TRANSPORT_MODES, PACKAGING_MATERIALS, SUSTAINABLE_PACKAGING_TYPES,
    EFFICIENCY_CRITERIA, LIFETIME_CRITERIA, LIFETIME_EXTENSION_SERVICES,
    TAKEBACK_SERVICES, EOL_INSTRUCTIONS_REQUIREMENTS, CRITICAL_RAW_MATERIALS,
    DESIGN_PRINCIPLES, is_fully_sustainable, DATABASE_TABLES,
    is_effective_admin,
    # Field mappings
    LIFETIME_EXTENSION_SERVICE_FIELDS, LIFETIME_FIELD_MAPPINGS,
    PACKAGING_FIELD_MAPPINGS
)


# Helper functions
def get_numeric_value(current_values, field_name, default=0.0):
    """Get numeric value from current values dict"""
    value = current_values.get(field_name)
    if value is None or value == '':
        return float(default) if default is not None else None
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default) if default is not None else None


def get_string_value(current_values, field_name, default=''):
    """Get string value from current values dict"""
    value = current_values.get(field_name)
    return str(value) if value is not None else default


def get_identifier_from_values(current_values):
    """
    Extract identifier from current_values for session state scoping.

    CRITICAL: Session state keys MUST be scoped per identifier to prevent data corruption.
    Without scoping, data entered for one PL3/GP ID will overwrite data for other identifiers.

    Returns the identifier string or 'unknown' if not found.
    """
    # Try GPID hierarchy identifiers first
    identifier = (
        get_string_value(current_values, 'GP ID', '') or
        get_string_value(current_values, 'Product Line 3 Code', '') or
        get_string_value(current_values, 'Product Line 2 Code', '') or
        get_string_value(current_values, 'Product Line 1 Code', '') or
        get_string_value(current_values, 'Product Group', '')
    )

    # If not found, try CID hierarchy
    if not identifier:
        identifier = get_string_value(current_values, 'CID', '')

    # Fallback if no identifier found (should never happen, but safety first)
    if not identifier:
        identifier = 'unknown'

    return identifier


def render_data_preview(current_values, category_fields, category_name="this category"):
    """Render a preview of existing data for the current category"""
    # Always show the preview section with clearer title
    with st.expander(f"📋 Existing Data Preview - {category_name} Tab Only", expanded=False):
        if not current_values:
            st.info("No saved data found - starting fresh")
        else:
            # Count total populated fields across all categories
            total_populated = sum(1 for v in current_values.values()
                                 if v not in [None, '', 'Not Set', 0])

            # Get relevant data for THIS category
            relevant_data = {k: v for k, v in current_values.items()
                            if k in category_fields and v not in [None, '', 'Not Set', 0]}

            # Show overview
            st.caption(f"📊 **Overall**: {total_populated} fields populated across all tabs")
            st.caption(f"📍 **This tab**: {len(relevant_data)} of {len(category_fields)} fields have data")

            st.divider()

            if relevant_data:
                st.write(f"**Saved values in {category_name} tab:**")
                for field, value in relevant_data.items():
                    if value and str(value).strip():
                        # Make field names more readable
                        display_name = field.replace('_', ' ').replace('EPD', 'EPD').replace('LCA', 'LCA')

                        # Normalize Y/N to Yes/No for better readability
                        display_value = value
                        if str(value) == 'Y':
                            display_value = 'Yes'
                        elif str(value) == 'N':
                            display_value = 'No'

                        st.write(f"• **{display_name}**: {display_value}")
            else:
                st.info(f"ℹ️ No data saved yet in the {category_name} tab fields")
                st.caption(f"Fields checked: {', '.join(category_fields)}")

        # Debug info to help troubleshoot
        if st.checkbox("🐛 Show debug info", key=f"debug_{hash(str(category_fields))}"):
            st.write(f"**current_values keys:** {list(current_values.keys()) if current_values else 'None'}")
            st.write(f"**category_fields:** {category_fields}")
            if current_values:
                st.write(f"**current_values sample:** {dict(list(current_values.items())[:3])}")


# Essential Tab
def render_essential_tab(current_values):
    """Render Essential Information tab"""
    data = {}

    st.markdown("#### Essential Information")

    # Show existing data preview for this category
    essential_fields = ["REVENUE", "EPD_Document_ID", "EPD_Link", "LCA_Document_ID", "LCA_Link"]
    render_data_preview(current_values, essential_fields, "Essential")

    # Revenue Section
    st.markdown("##### Revenue Information")

    with st.expander("ℹ️ Why do we need revenue data?"):
        st.markdown("""
            **Revenue** is used to calculate assessment coverage by business impact rather than just product count.

            - Provides percentage of revenue covered by circularity assessments
            - Helps prioritize assessments on high-impact products
            - Target: 80% coverage by revenue across divisions/business areas

            **Note:** This is the revenue for this specific item or group of items in USD.
            """)

    revenue_value = get_numeric_value(current_values, 'REVENUE', None)

    col1, col2 = st.columns([3, 1])
    with col1:
        revenue_input = st.number_input(
            "Revenue (in USD)",
            value=revenue_value if revenue_value is not None else 0.0,
            min_value=0.0,
            step=1000.0,
            format="%.2f",
            help="Enter the revenue for this item/group in USD",
            key="revenue_input"
        )

    with col2:
        st.markdown("<br>", unsafe_allow_html=True)  # Spacing
        revenue_provided = st.checkbox(
            "Revenue data available",
            value=revenue_value is not None and revenue_value > 0,
            key="revenue_provided_checkbox"
        )

    if revenue_provided and revenue_input > 0:
        data['REVENUE'] = revenue_input
        st.success(f"✅ Revenue: {revenue_input:,.2f}")
    elif revenue_provided:
        st.warning("⚠️ Please enter a revenue value greater than 0")

    st.divider()

    # EPD Section
    data.update(render_epd_section(current_values))
    
    st.divider()
    
    # LCA Section
    data.update(render_lca_section(current_values))
    
    return data


def render_epd_section(current_values):
    """Render EPD section"""
    data = {}
    
    st.markdown("##### Environmental Product Declaration (EPD)")
    
    with st.expander("ℹ️ What is an EPD?"):
        st.markdown("""
            An **EPD** is an independently verified document that communicates transparent and comparable information about the environmental impact of products. Based on ISO 14025 and EN 15804 standards.
            
            **Key benefits:**
            - Required for many green building certifications
            - Enables product comparison
            - Demonstrates environmental leadership
            """)
    
    epd_available = st.checkbox(
        "EPD available?",
        value=get_string_value(current_values, 'Environmental Product Declaration - EPD', 'No') == 'Yes',
        key="epd_available_checkbox"
    )
    
    if epd_available:
        data['Environmental Product Declaration - EPD'] = 'Yes'
        
        col1, col2 = st.columns(2)
        with col1:
            epd_doc_id = st.text_input(
                "EPD Document ID",
                value=get_string_value(current_values, 'EPD_Document_ID', ''),
                placeholder="e.g., EPD-ABC-123",
                key="epd_doc_id"
            )
            if epd_doc_id:
                data['EPD_Document_ID'] = epd_doc_id
        
        with col2:
            epd_link = st.text_input(
                "Link to EPD",
                value=get_string_value(current_values, 'EPD_Link', ''),
                placeholder="https://...",
                key="epd_link"
            )
            if epd_link:
                data['EPD_Link'] = epd_link
                
                if epd_link.startswith(('http://', 'https://')):
                    st.success("✅ Valid URL format")
                else:
                    st.warning("⚠️ URL should start with http:// or https://")
    else:
        data['Environmental Product Declaration - EPD'] = 'No'
    
    return data


def render_lca_section(current_values):
    """Render LCA section"""
    data = {}
    
    st.markdown("##### Life Cycle Assessment (LCA)")
    
    with st.expander("ℹ️ What is an LCA?"):
        st.markdown("""
        An **LCA** evaluates environmental impacts associated with all stages of a product's life 
        from raw material extraction through disposal. Based on ISO 14040/14044 standards.
        """)
    
    lca_available = st.checkbox(
        "LCA available?",
        value=get_string_value(current_values, 'Life Cycle Assessment', 'No') == 'Yes',
        key="lca_available_checkbox"
    )
    
    if lca_available:
        data['Life Cycle Assessment'] = 'Yes'
        
        col1, col2 = st.columns(2)
        with col1:
            lca_doc_id = st.text_input(
                "LCA Document ID",
                value=get_string_value(current_values, 'LCA_Document_ID', ''),
                placeholder="e.g., LCA-ABC-123",
                key="lca_doc_id"
            )
            if lca_doc_id:
                data['LCA_Document_ID'] = lca_doc_id
        
        with col2:
            lca_link = st.text_input(
                "Link to LCA",
                value=get_string_value(current_values, 'LCA_Link', ''),
                placeholder="https://...",
                key="lca_link"
            )
            if lca_link:
                data['LCA_Link'] = lca_link
                
                if lca_link.startswith(('http://', 'https://')):
                    st.success("✅ Valid URL format")
                else:
                    st.warning("⚠️ URL should start with http:// or https://")
    else:
        data['Life Cycle Assessment'] = 'No'
    
    return data


# Helper functions for Design tab
def export_parts_to_excel(parts_list):
    """Export parts list to Excel format"""
    if not parts_list:
        return None

    df = pd.DataFrame(parts_list)
    output = BytesIO()

    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Parts_List', index=False)

    return output.getvalue()

def import_parts_from_excel(file):
    """Import parts list from Excel with flexible column name mapping"""
    try:
        # Check if user is admin (for debug output)
        is_admin = is_effective_admin()

        # Reset file pointer to beginning (in case it was read before)
        if hasattr(file, 'seek'):
            file.seek(0)

        # Check how many sheets the Excel file has
        excel_file = pd.ExcelFile(file)
        available_sheets = excel_file.sheet_names

        df = None
        sheet_used = None

        if len(available_sheets) == 1:
            # Only one sheet - use it regardless of name
            sheet_used = available_sheets[0]
            df = pd.read_excel(file, sheet_name=sheet_used)
        else:
            # Multiple sheets - try common names
            sheet_names_to_try = ['Parts_List', 'Parts List', 'parts_list', 'parts list', 'PartsList', 'Sheet1']
            for sheet_name in sheet_names_to_try:
                if sheet_name in available_sheets:
                    df = pd.read_excel(file, sheet_name=sheet_name)
                    sheet_used = sheet_name
                    break

            if df is None:
                # None of the common names found
                st.error(f"❌ Could not find parts list sheet in multi-sheet Excel file.")
                st.error(f"Available sheets: {', '.join(available_sheets)}")
                st.info("💡 **Option 1:** Upload Excel file with only ONE sheet (any name works)\n\n"
                       "💡 **Option 2:** Name your parts sheet: 'Parts_List' or 'Parts List'")
                return None

        # Debug: Show what was actually read from Excel
        if is_admin:
            st.info(f"🔧 **[ADMIN ONLY]** 📄 Read Excel file: {file.name if hasattr(file, 'name') else 'unknown'}")
            st.info(f"🔧 **[ADMIN ONLY]** 📄 Sheet used: '{sheet_used}'")
            st.info(f"🔧 **[ADMIN ONLY]** 📊 Excel contains {len(df)} rows, {len(df.columns)} columns")
            st.info(f"🔧 **[ADMIN ONLY]** 📋 Column names: {list(df.columns)}")

        # Column name mapping - accepts multiple variations
        column_mapping = {
            'name': ['name', 'part name', 'name of part', 'part_name', 'partname'],
            'mass': ['mass', 'mass [g]', 'mass (g)', 'mass [kg]', 'mass_g', 'weight', 'weight [g]', 'weight (g)'],
            'type': ['type', 'type of part', 'part type', 'type_of_part', 'parttype'],
            'material': ['material', 'material type', 'materialtype']
        }

        # Normalize column names (lowercase, strip whitespace)
        df.columns = [str(col).lower().strip() for col in df.columns]

        # Map flexible column names to standard names and track original names
        renamed_columns = {}
        original_mass_column = None
        for standard_name, variations in column_mapping.items():
            for col in df.columns:
                if col in variations:
                    renamed_columns[col] = standard_name
                    # Track original mass column name to detect unit
                    if standard_name == 'mass':
                        original_mass_column = col
                    break

        # Rename columns
        df.rename(columns=renamed_columns, inplace=True)

        # Auto-detect unit from column name and convert kg to grams
        if original_mass_column and ('[kg]' in original_mass_column or '(kg)' in original_mass_column):
            df['mass'] = df['mass'] * 1000  # Convert kg to grams
            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** ⚖️ Detected kg unit in column '{original_mass_column}' - converting to grams (×1000)")

        # Validate required columns (after mapping)
        required_columns = ['name', 'mass', 'type', 'material']
        missing_columns = [col for col in required_columns if col not in df.columns]

        if missing_columns:
            st.error(f"❌ Missing required columns: {', '.join(missing_columns)}")
            st.info("💡 Accepted column names:\n" +
                   "- Name: 'name', 'part name', 'name of part'\n" +
                   "- Mass: 'mass', 'mass [g]', 'mass (g)', 'mass [kg]', 'weight'\n" +
                   "- Type: 'type', 'type of part', 'part type'\n" +
                   "- Material: 'material', 'material type'")
            # Reset file pointer for re-reading original columns
            if hasattr(file, 'seek'):
                file.seek(0)
            logger.error("Excel file missing required columns after mapping",
                        missing_columns=missing_columns,
                        available_columns=list(df.columns),
                        original_columns=[str(col) for col in pd.read_excel(file, sheet_name=sheet_used).columns])
            return None

        # Keep only required columns (drop calculated columns like recycling_rate, recyclable_mass)
        df = df[required_columns]

        parts_list = df.to_dict('records')

        # Check if file is empty
        if not parts_list:
            st.warning("⚠️ Excel file contains no parts. Please add parts to the file.")
            logger.warning("Imported Excel file contains no parts")
            return []

        # Type mapping - accept both display names, internal format, and abbreviations
        type_mapping = {
            # Internal format (as-is)
            "parts_with_a_single_recyclable_material": "Parts_with_a_single_recyclable_material",
            "parts_which_go_to_separation_process": "Parts_which_go_to_separation_process",
            "parts_which_require_selective_treatment": "Parts_which_require_selective_treatment",
            # Display names (user-friendly)
            "parts with a single recyclable material": "Parts_with_a_single_recyclable_material",
            "parts which go to separation process": "Parts_which_go_to_separation_process",
            "parts which require selective treatment": "Parts_which_require_selective_treatment",
            # With underscores but lowercase
            "parts with a single_recyclable_material": "Parts_with_a_single_recyclable_material",
            "parts which go to_separation_process": "Parts_which_go_to_separation_process",
            "parts which require_selective_treatment": "Parts_which_require_selective_treatment",
            # Abbreviated forms (common in exported Excel files)
            "single_recyclable_material": "Parts_with_a_single_recyclable_material",
            "single recyclable material": "Parts_with_a_single_recyclable_material",
            "separation_process": "Parts_which_go_to_separation_process",
            "separation process": "Parts_which_go_to_separation_process",
            "selective_treatment": "Parts_which_require_selective_treatment",
            "selective treatment": "Parts_which_require_selective_treatment",
            # Even shorter abbreviations
            "single material": "Parts_with_a_single_recyclable_material",
            "separation": "Parts_which_go_to_separation_process",
            "selective": "Parts_which_require_selective_treatment"
        }

        # Type display mapping (internal → display)
        type_display_reverse = {
            "Parts_with_a_single_recyclable_material": "Parts with a single recyclable material",
            "Parts_which_go_to_separation_process": "Parts which go to separation process",
            "Parts_which_require_selective_treatment": "Parts which require selective treatment"
        }

        # Process each part
        for idx, part in enumerate(parts_list):
            # Normalize type (handle different formats)
            original_type = str(part['type']).strip()
            normalized_type = original_type.lower().replace('_', ' ').strip()

            # Map to internal format
            if normalized_type in type_mapping:
                part['type'] = type_mapping[normalized_type]
            else:
                # Keep as-is if already in correct format
                if original_type not in type_display_reverse:
                    st.error(f"❌ Invalid type in row {idx + 2}: '{original_type}'")
                    st.info("💡 Valid types:\n" +
                           "- Parts with a single recyclable material\n" +
                           "- Parts which go to separation process\n" +
                           "- Parts which require selective treatment")
                    logger.error(f"Invalid part type in row {idx + 2}", invalid_type=original_type)
                    return None

            # Normalize material name (handle old Excel format with en dash instead of colon)
            material = str(part['material']).strip()
            if '–' in material or '—' in material:  # en dash or em dash
                original_material = material
                # Replace " – " (space + en dash + space) with ": " (colon + space)
                material = material.replace(' – ', ': ').replace(' — ', ': ')
                # Also handle case without spaces around dash
                material = material.replace('–', ':').replace('—', ':')
                part['material'] = material
                if is_admin:
                    st.info(f"🔧 **[ADMIN ONLY]** 🔄 Normalized material: '{original_material}' → '{material}'")

            # Get recycling rate
            rate = RECYCLING_RATES.get(part['type'], {}).get(part['material'], 0)

            if rate == 0:
                st.warning(f"⚠️ No recycling rate found for material '{part['material']}' in type '{part['type']}' (row {idx + 2})")
                logger.warning(f"No recycling rate found", part_name=part.get('name'), material=part['material'], type=part['type'])

            part['recycling_rate'] = rate
            part['recyclable_mass'] = part['mass'] * rate / 100

            # Add type_display
            part['type_display'] = type_display_reverse.get(part['type'], part['type'])

        # Debug: Show imported parts names
        if is_admin:
            part_names = [p.get('name', 'Unknown') for p in parts_list]
            st.info(f"🔧 **[ADMIN ONLY]** ✅ Parsed {len(parts_list)} parts from Excel: {', '.join(part_names)}")

        # Don't show success message here - will be shown after user confirms append/replace
        return parts_list
    except (KeyError, TypeError, ValueError) as e:
        logger.error("Failed to import parts list from Excel", exception=e, file_name=file.name if hasattr(file, 'name') else 'unknown')
        st.error(f"❌ Invalid parts list format. Please check the Excel file structure.")

        # Show detailed error for admin users
        if is_effective_admin():
            st.error(f"🔧 **[ADMIN ONLY]** Error details: {type(e).__name__}: {str(e)}")
            import traceback
            with st.expander("🔧 [ADMIN ONLY] Full Traceback", expanded=False):
                st.code(traceback.format_exc())
        return None
    except Exception as e:
        logger.error("Unexpected error importing parts list", exception=e, file_name=file.name if hasattr(file, 'name') else 'unknown')
        st.error(f"❌ Failed to import parts list: {str(e)}")

        # Show full traceback for admin users
        if is_effective_admin():
            import traceback
            with st.expander("🔧 [ADMIN ONLY] Full Traceback", expanded=False):
                st.code(traceback.format_exc())
        return None


# Design Tab - Full Implementation
def render_design_tab(current_values):
    """Render Design tab with circular design principles"""
    # IMPORTANT: Preserve ALL design fields to prevent data loss when switching pills
    # Use PERSISTENT session state keys that won't be cleared by Streamlit

    # CRITICAL FIX: Get identifier from SESSION STATE (user's current selection), NOT from current_values
    # current_values might have data from wrong hierarchy level (e.g., GP ID when user selected PL3)
    # This prevents parts being saved to wrong identifier's session key
    identifier = st.session_state.get('current_identifier', get_identifier_from_values(current_values))

    # Map widget keys to field names
    widget_to_field_map = {
        "product_type": "Product_Type",
        "threshold_exception": "Threshold_Exception",
        "exception_rationale": "Threshold_Exception_Rationale",
        "existing_weight": "Existing_Product_Weight",
        "redesigned_weight": "Redesigned_Product_Weight",
        "lifetime_doc_id": "Lifetime_Document_ID",
        "ecodesign_doc_id": "Ecodesign_Document_ID"
    }

    # CRITICAL: Copy widget values to persistent storage BEFORE widgets get cleared
    # FIX: Now scoped per identifier
    for widget_key, field_name in widget_to_field_map.items():
        if widget_key in st.session_state:
            widget_value = st.session_state[widget_key]
            # Only save if not empty/default
            if widget_value not in [None, "", False, 0, 0.0, "Not Set"]:
                persistent_key = f"design_data_{identifier}_{field_name}"
                st.session_state[persistent_key] = widget_value

    all_design_fields = [
        "Circular Design Principles Recyclability Rate",
        "Circular Design Principles Recyclability Rate Threshold",
        "Product_Type",
        "Threshold_Exception",
        "Threshold_Exception_Rationale",
        "Existing_Product_Weight",
        "Redesigned_Product_Weight",
        "Design_Resource_Reduction_Rate",
        "Circular Design Principles Resource Reduction Threshold",
        "Lifetime_Document_ID",
        "Ecodesign_Document_ID",
        "Product_Total_Weight"
    ]

    # Initialize data dict from PERSISTENT session state keys
    # FIX: Now scoped per identifier
    data = {}
    for field_name in all_design_fields:
        persistent_key = f"design_data_{identifier}_{field_name}"

        # Priority 1: Use persistent session state (won't be cleared by Streamlit)
        if persistent_key in st.session_state:
            value = st.session_state[persistent_key]
            # Only use if not empty/default
            if value not in [None, "", False, 0, 0.0, "Not Set"]:
                data[field_name] = value
            else:
                # Fall back to saved database value
                data[field_name] = current_values.get(field_name)
        else:
            # Priority 2: Fall back to saved database value
            data[field_name] = current_values.get(field_name)

    # CRITICAL: Always preserve recyclability_details (never None)
    # This prevents data loss when saving from a different pill

    # Debug logging for admins
    is_admin = is_effective_admin()

    # CRITICAL FIX: Use identifier-scoped session state key for parts list
    # This prevents data corruption when switching between identifiers
    parts_list_key = f"parts_list_{identifier}"

    if is_admin:
        st.info(f"🔧 **[ADMIN ONLY]** DEBUG identifier check: current={identifier}, parts_list_key={parts_list_key}")

    # Priority 1: Use parts from session state (identifier-scoped)
    if parts_list_key in st.session_state and st.session_state[parts_list_key]:
        # Use parts from session state (unsaved changes for THIS identifier)
        data['recyclability_details'] = json.dumps(st.session_state[parts_list_key])
        if is_admin:
            st.success(f"🔧 **[ADMIN ONLY]** DEBUG: Set recyclability_details from session state ({len(st.session_state[parts_list_key])} parts for {identifier})")
    else:
        # Priority 2: Fall back to saved data from database
        saved_details = current_values.get('recyclability_details')
        if saved_details is None or saved_details == '':
            data['recyclability_details'] = json.dumps([])  # Empty array as default
            if is_admin:
                st.info("🔧 **[ADMIN ONLY]** DEBUG: Set recyclability_details to empty array (no saved data)")
        else:
            data['recyclability_details'] = saved_details
            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** DEBUG: Set recyclability_details from saved data: {str(saved_details)[:100]}")

    st.markdown("#### Design: Circular Design Principles")

    # Show existing data preview for this category
    design_fields = [
        "Circular Design Principles Recyclability Rate",
        "Circular Design Principles Recyclability Rate Threshold",
        "Product_Type",
        "Threshold_Exception",
        "Threshold_Exception_Rationale",
        "Existing_Product_Weight",
        "Redesigned_Product_Weight",
        "Design_Resource_Reduction_Rate",
        "Circular Design Principles Resource Reduction Threshold",
        "Lifetime_Document_ID",
        "Ecodesign_Document_ID"
    ]
    render_data_preview(current_values, design_fields, "Design")

    st.info("""
    **Why this KPI matters:** Ensures products are designed for recyclability, reduced resource use, and long lifetime, aligning with EU Ecodesign standards.

    **Definition:** Product designed and maintained according to ABB Circular Design Principles, following standards EN 45555 and IEC 62635.

    **Threshold:** ≥ 80% recyclability rate.

    **Pass Condition:** Recyclability Rate ≥ Threshold.
    """)

    # Load evaluation results from session state first (for current session), then fall back to saved data
    # This ensures status persists across pill changes within the same session
    # IMPORTANT: Check persistent session state FIRST for evaluation (before database values)
    # Get values from persistent storage or database
    # FIX: Now scoped per identifier
    def get_design_value(field_name, default=None):
        persistent_key = f"design_data_{identifier}_{field_name}"
        if persistent_key in st.session_state and st.session_state[persistent_key] not in [None, "", 0, 0.0]:
            return st.session_state[persistent_key]
        if isinstance(default, (int, float)):
            return get_numeric_value(current_values, field_name, default)
        else:
            return get_string_value(current_values, field_name, default or '')

    recyclability_rate = get_design_value('Circular Design Principles Recyclability Rate', 0)
    recyclability_threshold = get_design_value('Circular Design Principles Recyclability Rate Threshold', 80)
    existing_weight = get_design_value('Existing_Product_Weight', 0)
    design_reduction_rate = get_design_value('Design_Resource_Reduction_Rate', 0)
    lifetime_doc_id = get_design_value('Lifetime_Document_ID', '')
    ecodesign_doc_id = get_design_value('Ecodesign_Document_ID', '')

    # Debug: Show what values we're using for evaluation
    if is_admin:
        with st.expander("🔧 [ADMIN DEBUG] Design Evaluation Values", expanded=False):
            st.write("**Values retrieved for design principle evaluation:**")
            debug_data = {
                'Field': ['existing_weight', 'design_reduction_rate', 'lifetime_doc_id', 'ecodesign_doc_id'],
                'Value': [existing_weight, design_reduction_rate, lifetime_doc_id, ecodesign_doc_id],
                'Type': [type(existing_weight).__name__, type(design_reduction_rate).__name__,
                        type(lifetime_doc_id).__name__, type(ecodesign_doc_id).__name__],
                'Truthy': [bool(existing_weight), bool(design_reduction_rate),
                          bool(lifetime_doc_id), bool(ecodesign_doc_id)]
            }
            st.dataframe(pd.DataFrame(debug_data), use_container_width=True)

    # CRITICAL FIX: Don't use stale session state if required data is missing
    # For optional principles, always recalculate to None if data not present
    design_evaluations = {
        'recyclability': st.session_state.get(f'design_{identifier}_recyclability_passed',
                        bool(recyclability_rate >= recyclability_threshold)),
        # Resource Reduction: Only use session state if existing_weight > 0 (data present)
        'resource_reduction': (st.session_state.get(f'design_{identifier}_resource_reduction_passed')
                              if existing_weight and existing_weight > 0
                              else None),
        # Long Lifetime: Only use session state if document ID present
        'long_lifetime': (st.session_state.get(f'design_{identifier}_long_lifetime_passed')
                         if lifetime_doc_id
                         else None),
        # System Change: Only use session state if document ID present
        'system_change': (st.session_state.get(f'design_{identifier}_system_change_passed')
                         if ecodesign_doc_id
                         else None)
    }

    if is_admin:
        with st.expander("🔧 [ADMIN DEBUG] Design Evaluations", expanded=False):
            st.write("**Design principle evaluation results:**")
            eval_data = []
            for key, value in design_evaluations.items():
                eval_data.append({
                    'Principle': key,
                    'Value': value,
                    'Type': type(value).__name__,
                    'Is None': value is None,
                    'Counts as Applied': value is not None
                })
            st.dataframe(pd.DataFrame(eval_data), use_container_width=True)

    # Create pills for each principle (replaces tabs for better performance)
    design_principle_options = [
        "Recyclability",
        "Resource Reduction",
        "Long Lifetime",
        "System Change"
    ]

    selected_principle = st.pills(
        "Select Design Principle",
        design_principle_options,
        selection_mode="single",
        default="Recyclability",
        key="design_principle_selector"
    )

    # Update session state when principle changes
    if selected_principle:
        st.session_state.active_design_principle_tab = selected_principle
    else:
        # Fallback if no selection
        if 'active_design_principle_tab' not in st.session_state:
            st.session_state.active_design_principle_tab = "Recyclability"

    st.markdown("---")

    # Tab 1: Recyclability Rate (MANDATORY)
    if st.session_state.active_design_principle_tab == "Recyclability":
        st.markdown("##### Design for Closing Resource Loops – Recyclability Rate")
        st.warning("⚠️ **This principle is MANDATORY for all products**")
        st.write("Standard: EN45555 and IEC/TR 62635")

        # User type and threshold configuration
        st.markdown("##### Recyclability Threshold Configuration")
        st.caption("ℹ️ **Default threshold: 80%** | Exception: 40% for EL Business Area (due to thermoset plastics) or with approved rationale")

        col1, col2 = st.columns(2)

        with col1:
            # Use persistent storage for product_type
            # FIX: Now scoped per identifier
            persistent_key_product_type = f"design_data_{identifier}_Product_Type"
            current_product_type = st.session_state.get(persistent_key_product_type, get_string_value(current_values, 'Product_Type', 'Other BA Product/Solution'))

            product_type = st.selectbox(
                "Product/Solution Type",
                options=["Other BA Product/Solution", "EL Product/Solution"],
                index=0 if current_product_type == "Other BA Product/Solution" else 1,
                key="product_type",
                help="EL products/solutions automatically get 40% threshold"
            )

            # Save to PERSISTENT session state
            st.session_state[persistent_key_product_type] = product_type

        with col2:
            # Determine default threshold based on product/solution type
            if product_type == "EL Product/Solution":
                # EL products always get 40%
                recyclability_threshold = 40.0
                st.info("🔧 **EL threshold: 40%** (automatic)")
            else:
                # Other BA products: 80% default with 40% exception option
                persistent_key_exception = f"design_data_{identifier}_Threshold_Exception"
                current_exception = st.session_state.get(persistent_key_exception, get_string_value(current_values, 'Threshold_Exception', False) == 'True')

                use_exception = st.checkbox(
                    "Request 40% threshold exception",
                    value=current_exception,
                    key="threshold_exception",
                    help="Check this box if you need the 40% threshold instead of 80%"
                )

                # Save to PERSISTENT session state
                st.session_state[persistent_key_exception] = use_exception

                if use_exception:
                    recyclability_threshold = 40.0

                    # Require justification for exception
                    persistent_key_rationale = f"design_data_{identifier}_Threshold_Exception_Rationale"
                    current_rationale = st.session_state.get(persistent_key_rationale, get_string_value(current_values, 'Threshold_Exception_Rationale', ''))

                    exception_rationale = st.text_area(
                        "Exception Rationale (Required)*",
                        value=current_rationale,
                        placeholder="e.g., 'High share of thermoset plastics and electronics'",
                        key="exception_rationale",
                        help="Please provide justification for using the 40% threshold"
                    )

                    # Save to PERSISTENT session state
                    st.session_state[persistent_key_rationale] = exception_rationale

                    if exception_rationale:
                        data['Threshold_Exception_Rationale'] = exception_rationale
                        st.success("✅ **Exception approved: 40%**")
                    else:
                        st.warning("⚠️ Rationale required for 40% exception")

                    data['Threshold_Exception'] = True
                else:
                    recyclability_threshold = 80.0
                    st.info("📊 **Standard threshold: 80%**")
                    data['Threshold_Exception'] = False

            # Store product type
            data['Product_Type'] = product_type

        # Display the threshold input (read-only based on logic above)
        recyclability_threshold_display = st.number_input(
            "Recyclability Rate Threshold (%)",
            value=recyclability_threshold,
            min_value=0.0,
            max_value=100.0,
            step=1.0,
            key="recyclability_threshold_display",
            disabled=True,
            help="Threshold is determined automatically based on product/solution type"
        )

        data['Circular Design Principles Recyclability Rate Threshold'] = recyclability_threshold

        # CRITICAL FIX: Use identifier-scoped session state key for parts list
        # This prevents data corruption when switching between identifiers
        parts_list_key = f"parts_list_{identifier}"

        # Initialize or reload parts list when identifier changes
        needs_reload = parts_list_key not in st.session_state

        if is_admin:
            st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Current identifier: {identifier} (from session state)")
            st.write(f"Parts list key: {parts_list_key}")
            st.write(f"Parts list in session: {'Yes' if parts_list_key in st.session_state else 'No'}")
            st.write(f"Needs reload: {needs_reload}")
            if parts_list_key in st.session_state:
                st.write(f"Current parts in session: {len(st.session_state[parts_list_key])} parts")

        if needs_reload:
            # Try to load from saved data
            # Get raw value first to check its type
            raw_parts = current_values.get('recyclability_details')

            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Loading parts list for identifier: {identifier}")
                if raw_parts is not None:
                    st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: recyclability_details type: {type(raw_parts).__name__}")
                    st.code(f"Value preview: {str(raw_parts)[:200]}")
                else:
                    st.warning("🔧 **[ADMIN ONLY]** ⚠️ DEBUG: recyclability_details is None or missing from current_values")
                    # Show what fields ARE in current_values
                    available_fields = [k for k in current_values.keys() if current_values.get(k) is not None]
                    st.write(f"Available fields with data: {len(available_fields)}")
                    if 'recyclability_details' in current_values:
                        st.write("Field 'recyclability_details' exists but value is None")
                    else:
                        st.write("Field 'recyclability_details' not in current_values dict")

            # Handle different possible formats
            parts_to_load = []
            if raw_parts:
                if isinstance(raw_parts, list):
                    # Already a list (direct from Snowflake VARIANT)
                    parts_to_load = raw_parts
                elif isinstance(raw_parts, dict):
                    # Might be a dict, try to use it
                    parts_to_load = [raw_parts] if raw_parts else []
                elif isinstance(raw_parts, str):
                    # String - try to parse as JSON
                    try:
                        parts_to_load = json.loads(raw_parts)
                    except (json.JSONDecodeError, TypeError):
                        if is_admin:
                            st.warning("🔧 **[ADMIN ONLY]** ⚠️ DEBUG: Failed to parse recyclability_details as JSON")
                        parts_to_load = []

            st.session_state[parts_list_key] = parts_to_load if parts_to_load else []

        # Unit selector at the top (outside expander so it's always visible)
        st.markdown("**Mass Unit Selection:**")

        # Initialize default unit in session state if not set
        if 'recyclability_mass_unit' not in st.session_state:
            st.session_state.recyclability_mass_unit = "kg (kilograms)"  # Default to kg for heavy products

        mass_unit = st.radio(
            "Select unit for mass entry and display",
            options=["g (grams)", "kg (kilograms)", "t (metric tons)"],
            horizontal=True,
            key="recyclability_mass_unit",
            help="Choose the most convenient unit for your product. All values are stored in grams internally."
        )

        # Extract unit abbreviation
        unit_abbr = mass_unit.split()[0]  # Gets "g", "kg", or "t"

        # Conversion factors to grams
        unit_to_grams = {
            "g": 1,
            "kg": 1000,
            "t": 1000000
        }
        conversion_factor = unit_to_grams[unit_abbr]

        with st.expander("➕ Add New Part", expanded=True):

            st.markdown("---")
            col1, col2, col3, col4 = st.columns([2, 1, 2, 2])

            with col1:
                part_name = st.text_input("Part Name", key="new_part_name")

            with col2:
                part_mass_input = st.number_input(
                    f"Mass ({unit_abbr})",
                    min_value=0.0,
                    step=0.1 if unit_abbr == "g" else (0.001 if unit_abbr == "kg" else 0.000001),
                    key="new_part_mass",
                    format="%.6f" if unit_abbr == "t" else ("%.3f" if unit_abbr == "kg" else "%.1f")
                )
                # Convert to grams for internal use
                part_mass = part_mass_input * conversion_factor

            with col3:
                # Part type selection with user-friendly names
                part_type_display = st.selectbox(
                    "Type of Part",
                    options=[
                        "Parts with a single recyclable material",
                        "Parts which go to separation process",
                        "Parts which require selective treatment"
                    ],
                    key="new_part_type"
                )

                # Map display names to internal keys
                part_type_mapping = {
                    "Parts with a single recyclable material": "Parts_with_a_single_recyclable_material",
                    "Parts which go to separation process": "Parts_which_go_to_separation_process",
                    "Parts which require selective treatment": "Parts_which_require_selective_treatment"
                }

                part_type = part_type_mapping[part_type_display]

            with col4:
                # Get available materials for selected part type
                available_materials = list(RECYCLING_RATES.get(part_type, {}).keys())

                if available_materials:
                    material = st.selectbox(
                        "Material",
                        options=available_materials,
                        key="new_part_material",
                        help=f"Materials available for {part_type_display}"
                    )

                    # Get recycling rate based on selection
                    recycling_rate = RECYCLING_RATES.get(part_type, {}).get(material, 0)
                else:
                    st.error(f"No materials available for {part_type_display}")
                    material = ""
                    recycling_rate = 0

            # Show recycling rate and calculated recyclable mass
            if material and part_mass > 0:
                recyclable_mass = part_mass * recycling_rate / 100

                col1, col2, col3 = st.columns(3)
                with col1:
                    # Color-code based on recycling rate
                    if recycling_rate >= 80:
                        st.success(f"♻️ {recycling_rate}% Recyclable")
                    elif recycling_rate >= 40:
                        st.warning(f"⚠️ {recycling_rate}% Recyclable")
                    else:
                        st.error(f"❌ {recycling_rate}% Recyclable")

                with col2:
                    # Display in selected unit
                    recyclable_mass_display = recyclable_mass / conversion_factor
                    # Use new-style format for f-strings (without %)
                    format_str = ".6f" if unit_abbr == "t" else (".3f" if unit_abbr == "kg" else ".2f")
                    st.metric("Recyclable Mass", f"{recyclable_mass_display:{format_str}} {unit_abbr}")

                with col3:
                    if st.button("Add Part", type="primary"):
                        if part_name and part_mass > 0:
                            st.session_state[parts_list_key].append({
                                'name': part_name,
                                'mass': part_mass,
                                'type': part_type,
                                'type_display': part_type_display,
                                'material': material,
                                'recycling_rate': recycling_rate,
                                'recyclable_mass': recyclable_mass
                            })
                            st.success(f"Added {part_name}")
                            st.rerun()
                        else:
                            st.error("Please fill in part name and mass")
            else:
                st.info("Enter part details to see recyclability information")

        # Display parts table
        if st.session_state[parts_list_key]:
            st.markdown("#### Parts List")

            # Convert to DataFrame for display
            parts_df = pd.DataFrame(st.session_state[parts_list_key])

            # Add column headers
            col1, col2, col3, col4, col5, col6, col7 = st.columns([2, 1, 2, 2, 1, 1, 1])
            with col1:
                st.markdown("**Part Name**")
            with col2:
                st.markdown(f"**Mass ({unit_abbr})**")
            with col3:
                st.markdown("**Type**")
            with col4:
                st.markdown("**Material**")
            with col5:
                st.markdown("**Rate**")
            with col6:
                st.markdown(f"**Recyclable ({unit_abbr})**")
            with col7:
                st.markdown("**Delete**")

            # Add parts rows
            for idx, row in parts_df.iterrows():
                col1, col2, col3, col4, col5, col6, col7 = st.columns([2, 1, 2, 2, 1, 1, 1])

                with col1:
                    st.text(row['name'])
                with col2:
                    # Display mass in selected unit
                    mass_display = row['mass'] / conversion_factor
                    format_str = ".6f" if unit_abbr == "t" else (".3f" if unit_abbr == "kg" else ".1f")
                    st.text(f"{mass_display:{format_str}} {unit_abbr}")
                with col3:
                    st.text(row['type'].replace('_', ' ').title())
                with col4:
                    st.text(row['material'])
                with col5:
                    st.text(f"{row['recycling_rate']}%")
                with col6:
                    # Display recyclable mass in selected unit
                    recyclable_display = row['recyclable_mass'] / conversion_factor
                    st.text(f"{recyclable_display:{format_str}} {unit_abbr}")
                with col7:
                    if st.button("🗑️", key=f"delete_{idx}"):
                        st.session_state[parts_list_key].pop(idx)
                        st.rerun()

            # Calculate totals
            st.markdown("---")
            total_mass = sum(p['mass'] for p in st.session_state[parts_list_key])
            total_recyclable = sum(p['recyclable_mass'] for p in st.session_state[parts_list_key])
            overall_rate = (total_recyclable / total_mass * 100) if total_mass > 0 else 0

            # Cap at 100% to prevent display issues
            overall_rate = min(100.0, overall_rate)

            # KPI Evaluation Section
            st.markdown("#### KPI Evaluation")

            col1, col2, col3, col4 = st.columns(4)

            with col1:
                # Display total mass in selected unit
                total_mass_display = total_mass / conversion_factor
                format_str = ".6f" if unit_abbr == "t" else (".3f" if unit_abbr == "kg" else ".1f")
                st.metric("Total Mass", f"{total_mass_display:{format_str}} {unit_abbr}")

            with col2:
                # Display recyclable mass in selected unit
                total_recyclable_display = total_recyclable / conversion_factor
                st.metric("Recyclable Mass", f"{total_recyclable_display:{format_str}} {unit_abbr}")

            with col3:
                color = "🟢" if overall_rate >= recyclability_threshold else "🔴"
                st.metric(
                    "Recyclability Rate",
                    f"{color} {overall_rate:.2f}%",
                    delta=f"{overall_rate - recyclability_threshold:.2f}% vs threshold"
                )

            with col4:
                if overall_rate >= recyclability_threshold:
                    st.success("✅ KPI Met")
                else:
                    gap = recyclability_threshold - overall_rate
                    st.error(f"❌ {gap:.1f}% below")

            # Store the calculated values
            data['Circular Design Principles Recyclability Rate'] = overall_rate
            data['Product_Total_Weight'] = total_mass / 1000  # Convert to kg

            # Store the evaluation result (both in dict and session state for persistence)
            recyclability_passed = overall_rate >= recyclability_threshold
            design_evaluations['recyclability'] = recyclability_passed
            st.session_state[f'design_{identifier}_recyclability_passed'] = recyclability_passed

            # Option to save parts details as JSON
            data['recyclability_details'] = json.dumps(st.session_state[parts_list_key])
            if is_admin:
                st.warning(f"🔧 **[ADMIN ONLY]** DEBUG: OVERWRITING recyclability_details on Recyclability pill ({len(st.session_state[parts_list_key])} parts)")

            # Progress bar visualization
            st.markdown("#### Progress to Target")
            # Protect against NaN values
            safe_rate = 0 if (overall_rate is None or math.isnan(overall_rate)) else overall_rate
            safe_threshold = 70 if (recyclability_threshold is None or math.isnan(recyclability_threshold) or recyclability_threshold <= 0) else recyclability_threshold
            progress = min(safe_rate / safe_threshold, 1.0)
            st.progress(progress)

            if overall_rate < recyclability_threshold:
                additional_needed = (recyclability_threshold * total_mass / 100) - total_recyclable
                st.info(f"💡 Need {additional_needed:.1f}g more recyclable mass to meet threshold")

        else:
            st.info("No parts added yet. Add parts above or import from Excel.")
            # Still store the threshold even if no parts
            data['Circular Design Principles Recyclability Rate'] = 0.0
            data['Product_Total_Weight'] = 0.0
            data['recyclability_details'] = json.dumps([])
            if is_admin:
                st.warning("🔧 **[ADMIN ONLY]** DEBUG: OVERWRITING recyclability_details to empty array on Recyclability pill (no parts)")
            # Update evaluation (don't replace the whole dict)
            design_evaluations['recyclability'] = False

        # Import/Export Parts - Available always (even when parts list is empty)
        st.markdown("#### Import/Export Parts")
        col1, col2 = st.columns(2)

        with col1:
            # Export only available if parts exist
            if st.session_state.get(parts_list_key):
                excel_data = export_parts_to_excel(st.session_state[parts_list_key])
                st.download_button(
                    "📥 Export Parts List",
                    data=excel_data,
                    file_name=f"parts_list_{datetime.now().strftime('%Y%m%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            else:
                st.caption("💡 Add parts to enable export")

        with col2:
            # Import always available
            # Track which file has been processed to prevent infinite rerun loop
            processed_files_key = f"processed_import_files_{identifier}"
            if processed_files_key not in st.session_state:
                st.session_state[processed_files_key] = set()

            uploaded = st.file_uploader("📤 Import Parts List", type=['xlsx'], key=f"parts_uploader_{identifier}")
            if uploaded:
                # Create unique file identifier based on name and size
                file_id = f"{uploaded.name}_{uploaded.size}"

                # Only process if we haven't processed this exact file yet
                if file_id not in st.session_state[processed_files_key]:
                    imported_parts = import_parts_from_excel(uploaded)
                    if imported_parts:
                        # Check if there are existing parts
                        existing_parts = st.session_state.get(parts_list_key, [])

                        if existing_parts:
                            # Show append/replace choice
                            st.warning(f"⚠️ You have {len(existing_parts)} existing parts. Choose how to handle import:")
                            import_mode = st.radio(
                                "Import mode:",
                                options=["Replace existing parts", "Add to existing parts"],
                                key=f"import_mode_{identifier}",
                                help="Replace: Deletes current parts and uses only imported parts\nAdd: Keeps current parts and adds imported parts"
                            )

                            col_confirm, col_cancel = st.columns(2)
                            with col_confirm:
                                if st.button("✅ Confirm Import", type="primary", key=f"confirm_import_{identifier}"):
                                    if import_mode == "Replace existing parts":
                                        # Replace: overwrite existing parts
                                        st.session_state[parts_list_key] = imported_parts
                                        st.session_state[processed_files_key].add(file_id)
                                        st.success(f"✅ Replaced with {len(imported_parts)} parts from Excel")
                                    else:
                                        # Add: append to existing parts
                                        st.session_state[parts_list_key] = existing_parts + imported_parts
                                        st.session_state[processed_files_key].add(file_id)
                                        st.success(f"✅ Added {len(imported_parts)} parts (Total: {len(existing_parts) + len(imported_parts)} parts)")
                                    st.rerun()
                            with col_cancel:
                                if st.button("❌ Cancel", key=f"cancel_import_{identifier}"):
                                    # Clear the uploaded file by removing it from processed files
                                    # This allows user to upload again if needed
                                    st.info("Import cancelled")
                                    st.rerun()
                        else:
                            # No existing parts - just import directly
                            st.session_state[parts_list_key] = imported_parts
                            st.session_state[processed_files_key].add(file_id)
                            st.success(f"✅ Successfully imported {len(imported_parts)} parts")
                            st.rerun()
                else:
                    # File already processed - just show the parts
                    st.info(f"✅ Imported {len(st.session_state.get(parts_list_key, []))} parts")

        # Option to clear all parts
        # Use session state for confirmation to avoid nested button issues
        clear_confirmation_key = f"confirm_clear_parts_{identifier}"

        if clear_confirmation_key not in st.session_state:
            st.session_state[clear_confirmation_key] = False

        if st.session_state[clear_confirmation_key]:
            # Show confirmation dialog
            st.warning("⚠️ Are you sure you want to clear all parts?")
            col1, col2 = st.columns(2)
            with col1:
                if st.button("Yes, Clear All", type="primary", key=f"confirm_yes_{identifier}"):
                    st.session_state[parts_list_key] = []
                    st.session_state[clear_confirmation_key] = False
                    st.rerun()
            with col2:
                if st.button("Cancel", key=f"confirm_cancel_{identifier}"):
                    st.session_state[clear_confirmation_key] = False
                    st.rerun()
        else:
            # Show clear button
            if st.button("Clear All Parts", key=f"clear_parts_btn_{identifier}"):
                st.session_state[clear_confirmation_key] = True
                st.rerun()

    # Tab 2: Resource Reduction
    elif st.session_state.active_design_principle_tab == "Resource Reduction":
        st.markdown("##### Design for Reduced Resource Consumption")
        st.write("Reduction in weight percent (w/w%) of re-designed product vs existing product")
        st.caption("ℹ️ **Formula:** DRR % = (Existing weight - Redesigned weight) / Existing weight × 100")

        apply_resource_reduction = st.checkbox(
            "Apply this principle to the product",
            value=bool(get_numeric_value(current_values, 'Existing_Product_Weight', 0)),
            key="apply_resource_reduction"
        )

        if apply_resource_reduction:
            # Fixed threshold - no exceptions allowed
            resource_threshold = 10.0

            # Display threshold information prominently
            st.warning("⚠️ **Resource Reduction Threshold: 10%** (Mandatory for all Business Areas)")
            st.caption("This threshold is fixed and applies universally - no exceptions are permitted")

            # Store the fixed threshold
            data['Circular Design Principles Resource Reduction Threshold'] = resource_threshold

            col1, col2 = st.columns(2)

            with col1:
                persistent_key_existing = f"design_data_{identifier}_Existing_Product_Weight"
                current_existing_weight = st.session_state.get(persistent_key_existing, get_numeric_value(current_values, 'Existing_Product_Weight', 0.0))

                existing_weight = st.number_input(
                    "Existing Product Weight (kg)",
                    value=float(current_existing_weight) if current_existing_weight else 0.0,
                    min_value=0.0,
                    step=0.1,
                    key="existing_weight"
                )

                # Save to PERSISTENT session state
                st.session_state[persistent_key_existing] = existing_weight
                data['Existing_Product_Weight'] = existing_weight

            with col2:
                persistent_key_redesigned = f"design_data_{identifier}_Redesigned_Product_Weight"
                current_redesigned_weight = st.session_state.get(persistent_key_redesigned, get_numeric_value(current_values, 'Redesigned_Product_Weight', 0.0))

                redesigned_weight = st.number_input(
                    "Re-designed Product Weight (kg)",
                    value=float(current_redesigned_weight) if current_redesigned_weight else 0.0,
                    min_value=0.0,
                    step=0.1,
                    key="redesigned_weight"
                )

                # Save to PERSISTENT session state
                st.session_state[persistent_key_redesigned] = redesigned_weight
                data['Redesigned_Product_Weight'] = redesigned_weight

            # Calculate DRR
            if existing_weight > 0:
                # Handle edge case where redesigned_weight might be None or NaN
                safe_redesigned = redesigned_weight if (redesigned_weight is not None and not math.isnan(redesigned_weight)) else 0.0

                drr = ((existing_weight - safe_redesigned) / existing_weight) * 100
                # Protect against NaN result
                drr = 0.0 if (drr is None or math.isnan(drr)) else drr

                data['Design_Resource_Reduction_Rate'] = drr

                # Evaluation against fixed 10% threshold
                resource_met = drr >= resource_threshold
                design_evaluations['resource_reduction'] = resource_met
                st.session_state[f'design_{identifier}_resource_reduction_passed'] = resource_met

                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("Reduction", f"{drr:.2f}%")
                with col2:
                    st.metric("Saved", f"{existing_weight - safe_redesigned:.2f} kg")
                with col3:
                    if resource_met:
                        st.success("✅ PASSED (≥10%)")
                    else:
                        gap = resource_threshold - drr
                        st.error(f"❌ FAILED ({gap:.2f}% below 10%)")

                # Formula display
                st.caption(f"DRR = (Existing - Redesigned) / Existing × 100 = ({existing_weight} - {safe_redesigned}) / {existing_weight} × 100 = {drr:.2f}%")

                # Visual progress toward fixed threshold
                # Protect against NaN values
                safe_drr = 0 if (drr is None or math.isnan(drr)) else drr
                safe_resource_threshold = 10 if (resource_threshold is None or math.isnan(resource_threshold) or resource_threshold <= 0) else resource_threshold

                if safe_drr < safe_resource_threshold:
                    progress = min(safe_drr / safe_resource_threshold, 1.0)
                    st.progress(progress)
                    st.info(f"💡 Need {safe_resource_threshold - safe_drr:.2f}% more reduction to meet the 10% threshold")
                else:
                    st.progress(1.0)
                    st.success(f"✅ Exceeds threshold by {safe_drr - safe_resource_threshold:.2f}%")
            else:
                st.warning("Enter existing weight to calculate reduction")
        else:
            st.info("This principle is not applied to this product")
            design_evaluations['resource_reduction'] = None
            # CRITICAL: Clear database fields when principle is not applied
            data['Existing_Product_Weight'] = None
            data['Redesigned_Product_Weight'] = None
            data['Design_Resource_Reduction_Rate'] = None
            data['Circular Design Principles Resource Reduction Threshold'] = None
            # Clear persistent session state
            st.session_state.pop('design_data_Existing_Product_Weight', None)
            st.session_state.pop('design_data_Redesigned_Product_Weight', None)
            st.session_state.pop('design_data_Design_Resource_Reduction_Rate', None)

    # Tab 3: Long Lifetime
    elif st.session_state.active_design_principle_tab == "Long Lifetime":
        st.markdown("##### Design for Long Lifetime")
        st.write("Product designed and maintained for extending its lifetime")

        apply_long_lifetime = st.checkbox(
            "Apply this principle to the product",
            value=bool(get_string_value(current_values, 'Lifetime_Document_ID', '')),
            key="apply_long_lifetime"
        )

        if apply_long_lifetime:
            persistent_key_lifetime_doc = f"design_data_{identifier}_Lifetime_Document_ID"
            current_lifetime_doc = st.session_state.get(persistent_key_lifetime_doc, get_string_value(current_values, 'Lifetime_Document_ID', ''))

            lifetime_doc_id = st.text_input(
                "Lifetime Document ID",
                value=current_lifetime_doc,
                placeholder="e.g., 'LCA-2025-001' or 'Lifetime Report v2.3'",
                key="lifetime_doc_id",
                help="Enter document reference or ID for lifetime specifications"
            )

            # Save to PERSISTENT session state
            st.session_state[persistent_key_lifetime_doc] = lifetime_doc_id
            data['Lifetime_Document_ID'] = lifetime_doc_id

            # Evaluation
            has_lifetime_spec = bool(lifetime_doc_id)
            design_evaluations['long_lifetime'] = has_lifetime_spec
            st.session_state[f'design_{identifier}_long_lifetime_passed'] = has_lifetime_spec

            if has_lifetime_spec:
                st.success("✅ Lifetime specification documented")
            else:
                st.warning("⚠️ Provide lifetime documentation")
        else:
            st.info("This principle is not applied to this product")
            design_evaluations['long_lifetime'] = None
            # CRITICAL: Clear database field when principle is not applied
            data['Lifetime_Document_ID'] = None
            # Clear persistent session state
            st.session_state.pop('design_data_Lifetime_Document_ID', None)

    # Tab 4: System Change
    elif st.session_state.active_design_principle_tab == "System Change":
        st.markdown("##### Design for System Change – Lowering Environmental Impact")
        st.write("Considering the entire value chain to lower environmental impact")
        st.write("Standard: ISO 14006:2020")

        apply_system_change = st.checkbox(
            "Apply this principle to the product",
            value=bool(get_string_value(current_values, 'Ecodesign_Document_ID', '')),
            key="apply_system_change"
        )

        if apply_system_change:
            persistent_key_ecodesign_doc = f"design_data_{identifier}_Ecodesign_Document_ID"
            current_ecodesign_doc = st.session_state.get(persistent_key_ecodesign_doc, get_string_value(current_values, 'Ecodesign_Document_ID', ''))

            ecodesign_doc_id = st.text_input(
                "Ecodesign Report Document ID",
                value=current_ecodesign_doc,
                placeholder="e.g., 'ECO-2025-001' or 'ISO14006 Report v1.5'",
                key="ecodesign_doc_id",
                help="Enter document reference or ID for ecodesign report (ISO 14006:2020)"
            )

            # Save to PERSISTENT session state
            st.session_state[persistent_key_ecodesign_doc] = ecodesign_doc_id
            data['Ecodesign_Document_ID'] = ecodesign_doc_id

            # Evaluation
            system_change_met = bool(ecodesign_doc_id)
            design_evaluations['system_change'] = system_change_met
            st.session_state[f'design_{identifier}_system_change_passed'] = system_change_met

            if system_change_met:
                st.success("✅ Ecodesign report documented")
            else:
                st.warning("⚠️ Provide document ID")
        else:
            st.info("This principle is not applied to this product")
            design_evaluations['system_change'] = None
            # CRITICAL: Clear database field when principle is not applied
            data['Ecodesign_Document_ID'] = None
            # Clear persistent session state
            st.session_state.pop('design_data_Ecodesign_Document_ID', None)

    # Overall KPI Evaluation
    st.markdown("---")
    st.markdown("#### Overall Design KPI Evaluation")

    # Check mandatory recyclability
    mandatory_met = design_evaluations.get('recyclability', False)

    # Count optional principles
    optional_applied = [k for k in ['resource_reduction', 'long_lifetime', 'system_change']
                    if design_evaluations.get(k) is not None]
    optional_passed = [k for k in optional_applied if design_evaluations.get(k)]

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        if mandatory_met:
            st.success("✅ Recyclability")
        else:
            st.error("❌ Recyclability")
        st.caption("(Mandatory)")

    with col2:
        st.metric("Optional Applied", f"{len(optional_applied)}/3")

    with col3:
        st.metric("Optional Passed", f"{len(optional_passed)}/{len(optional_applied) if optional_applied else 3}")

    with col4:
        if mandatory_met:
            st.success("🎯 **KPI MET**")
            if optional_passed:
                st.caption(f"+ {len(optional_passed)} optional")
        else:
            st.error("❌ **KPI FAILED**")
            st.caption("Mandatory not met")

    # Detailed summary
    with st.expander("View Design Principles Summary"):
        summary_data = []
        for key, name in [
            ('recyclability', 'Recyclability'),
            ('resource_reduction', 'Resource Reduction'),
            ('long_lifetime', 'Long Lifetime'),
            ('system_change', 'System Change')
        ]:
            status = design_evaluations.get(key)
            if status is None:
                status_text = "Not Applied"
                icon = "➖"
            elif status:
                status_text = "Passed"
                icon = "✅"
            else:
                status_text = "Failed"
                icon = "❌"

            summary_data.append({
                "Principle": name,
                "Mandatory": "Yes" if key == 'recyclability' else "No",
                "Status": f"{icon} {status_text}"
            })

        summary_df = pd.DataFrame(summary_data)
        st.dataframe(summary_df, use_container_width=True)

    return data


# Sourcing Tab - Full Implementation
def render_sourcing_tab(current_values):
    """Render Sourcing tab for sustainable materials"""
    data = {}

    # CRITICAL FIX: Get identifier from SESSION STATE (user's current selection), NOT from current_values
    # current_values might have data from wrong hierarchy level
    identifier = st.session_state.get('current_identifier', get_identifier_from_values(current_values))
    parts_list_key = f"parts_list_{identifier}"

    st.markdown("#### Sourcing: Sustainable Material Content")

    # Show existing data preview for this category
    sourcing_fields = [
        "Product_Total_Weight",
        "Sustainable Material Content Threshold",
        "Sustainable Material Content",
        "Certification_Scheme",
        "Product_Sustainable_Material_Mechanical_Recycled",
        "Product_Sustainable_Material_Chemical_Recycled",
        "Product_Sustainable_Material_Biobased",
        "Product_Sustainable_Material_PostIndustrial",
        "Product_Sustainable_Material_PostConsumer",
        "Product_Sustainable_Material_CertifiedLowEmission"
    ]
    render_data_preview(current_values, sourcing_fields, "Sourcing")

    st.info("""
    **Why this KPI matters:** Promotes the use of recycled, renewable, or low-emission materials to reduce the environmental footprint of production.

    **Definition:** Measures the share of sustainable materials (recycled, biobased, or low-emission) used in the product.

    **Threshold:** ≥ 25%.

    **Pass Condition:** Sustainable Content ≥ 25%.
    """)

    st.markdown("##### 📋 Measurement & Threshold")

    with st.expander("📖 Definition & Objective", expanded=False):
        st.markdown("""
        **Ideally**, suppliers would get sustainable materials content certified via a reputable certification scheme.
        Alternatively, a third party could assure the sustainable materials content figures. As a last resort, the
        word of the supplier can be accepted.

        The desired threshold for ELDS is **at least 25% sustainable material content** (in weight).

        **Measurement:**
        Amongst all materials sourced for a product, a certain weight percentage of these materials should fall
        within the category of sustainable materials (as defined above).

        **Indicator weight percent (w/w%) = [Weight (kg) of SRM / Weight (kg) of all raw materials]**

        Where **SRM** = Sustainable Raw Materials (polymers + metals as defined below)
        """)

    st.caption("⚠️ **Mandatory Threshold:** At least 25% sustainable material content (no exceptions allowed)")

    # Try to get total weight from Design tab
    if parts_list_key in st.session_state and st.session_state[parts_list_key]:
        total_weight_g = sum(p['mass'] for p in st.session_state[parts_list_key])
        total_weight_kg = total_weight_g / 1000
        st.info(f"Using total weight from Design tab: {total_weight_kg:.2f} kg")
    else:
        total_weight_kg = st.number_input(
            "Total Product Weight (kg)",
            value=get_numeric_value(current_values, 'Product_Total_Weight', 0.0),
            min_value=0.0,
            step=0.1,
            key="total_weight_sourcing"
        )

    data['Product_Total_Weight'] = total_weight_kg

    # Fixed threshold per EU Taxonomy - no exceptions
    threshold = 25.0

    # Store the fixed threshold
    data['Sustainable Material Content Threshold'] = threshold

    # Add detailed list of sustainable materials
    st.markdown("---")
    st.markdown("##### 📚 List of 'Sustainable' Raw Materials")

    with st.expander("🔍 View Detailed Material Definitions"):
        st.markdown("""
        ### Polymers (plastics)

        **• Mechanically recycled**
        - Obtained from recovered post-consumer plastic waste through mechanical processes
        - Mass-balance certification should be avoided

        **• Chemically recycled**
        - Obtained from recovered post-consumer plastic waste through chemical processes (i.e., depolymerization
          into monomers using solvents or conversion of plastic waste into pyrolysis oil)
        - Mass-balance certification, like ISCC, can be accepted

        **• Biobased (renewable)**
        - Obtained from sustainably-grown, renewable feedstock (agricultural-based bio-waste or forest-based
          bio-waste are acceptable as long as they are waste materials not suitable for human/animal consumption).
        - Agricultural-based bio-waste shall comply with criteria laid out in Article 29, paragraphs 2 to 5, of
          Directive (EU) 2018/2001
        - Forest-based bio-waste shall comply with criteria laid out in Article 29, paragraphs 6 and 7
        - Forest-based bio-waste shall be FSC or PEFC certified. If not certified, FSC or PEFC central/national
          risk assessment required
        - Bio-based material shall be recyclable, and have a lower product carbon footprint than their conventional,
          fossil alternative
        - Mass-balance certification, like ISCC, can be accepted

        ---

        ### Metals

        **• Post-industrial recycled material**
        - "Material diverted from the waste stream during a manufacturing process", and post-consumer:
          "material generated by households or industry in their role as end users of the product which can no
          longer be used for its intended purpose"
        - Material diverted by a supplier from the waste stream of a manufacturer's own operations, or
          internal/in-house scrap (material generated in a process and capable of being reclaimed), or rework,
          regrind or scrap materials generated in-process that is reintroduced in the same process shall not be
          considered "sustainable" here

        **• Certified low-emission metals**
        - Metals that have been generated using low-emission processes, e.g., green hydrogen, renewable energy,
          eliminating/replacing emission intensive processing steps, etc.
        - Renewable energy certificates to reduce the emissions of the metal are not accepted
        - Mass-balance certification is accepted
        """)

    st.markdown("---")

    # Certification selection
    current_cert = get_string_value(current_values, 'Certification_Scheme', CERTIFICATION_SCHEMES[0])
    try:
        cert_index = CERTIFICATION_SCHEMES.index(current_cert)
    except ValueError:
        cert_index = 0

    certification = st.selectbox(
        "Certification Method",
        options=CERTIFICATION_SCHEMES,
        index=cert_index,
        key="certification_scheme",
        help="Ideally use reputable certification scheme, third-party assurance as alternative, supplier declaration as last resort"
    )
    data['Certification_Scheme'] = certification

    # Material input sections
    st.markdown("---")
    sustainable_weights = {}

    for category, materials in SUSTAINABLE_MATERIALS_DEFINITIONS.items():
        st.markdown(f"##### {category}")

        # Show category description
        if category == "Polymers (plastics)":
            with st.expander("ℹ️ View Polymer Sustainability Criteria"):
                st.markdown("""
                **Accepted sustainable polymers:**
                - **Mechanically recycled**: Post-consumer waste, mechanical processes only
                - **Chemically recycled**: Chemical depolymerization or pyrolysis accepted
                - **Biobased**: From renewable feedstock, must be recyclable

                **Certification notes:**
                - Mass-balance avoided for mechanical recycling
                - ISCC accepted for chemical recycling and biobased
                - FSC/PEFC required for forest-based materials
                """)
        else:  # Metals
            with st.expander("ℹ️ View Metal Sustainability Criteria"):
                st.markdown("""
                **Accepted sustainable metals:**
                - **Post-industrial**: Diverted from waste stream (excludes same-process reclaim)
                - **Post-consumer**: End-of-life products from users
                - **Low-emission**: Green hydrogen/renewable energy processes

                **Not accepted:**
                - Internal remelting/regrinding
                - Renewable energy certificates alone
                """)

        # Input fields for each material type
        cols = st.columns(len(materials))
        category_total = 0

        for idx, (material_name, material_info) in enumerate(materials.items()):
            with cols[idx]:
                # Show description as tooltip
                weight = st.number_input(
                    material_name,
                    value=get_numeric_value(current_values, material_info['field'], 0.0),
                    min_value=0.0,
                    step=0.01,
                    key=f"sustainable_{material_info['field']}",
                    help=material_info['description']
                )

                sustainable_weights[material_name] = weight

                # Handle NaN values - convert to 0 for calculations and display
                safe_weight = 0 if pd.isna(weight) else weight
                category_total += safe_weight
                data[material_info['field']] = safe_weight

                # Show percentage if total weight is set
                if total_weight_kg > 0:
                    pct = (safe_weight / total_weight_kg) * 100
                    st.caption(f"{pct:.2f}%")
                else:
                    st.caption("0.00%")

        # Category total - handle NaN
        safe_category_total = 0 if pd.isna(category_total) else category_total
        st.metric(f"{category} Total", f"{safe_category_total:.2f} kg")

    # Calculate totals and percentage
    st.markdown("---")
    st.markdown("#### Sustainable Material Assessment")

    # Handle NaN values in sustainable_weights before summing
    safe_sustainable_weights = [0 if pd.isna(v) else v for v in sustainable_weights.values()]
    total_sustainable = sum(safe_sustainable_weights)

    # Handle NaN in total_sustainable
    if pd.isna(total_sustainable):
        total_sustainable = 0

    if total_weight_kg > 0:
        sustainable_percentage = (total_sustainable / total_weight_kg) * 100
        # Handle NaN in percentage calculation
        if pd.isna(sustainable_percentage):
            sustainable_percentage = 0
        all_raw_materials = total_weight_kg  # Assuming all product weight is raw materials
    else:
        sustainable_percentage = 0
        all_raw_materials = 0

    # Formula display
    st.caption("Formula: Indicator weight percent (w/w%) = [Weight (kg) of SRM / Weight (kg) of all raw materials] × 100")

    # Results display
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("All Raw Materials", f"{all_raw_materials:.2f} kg")

    with col2:
        st.metric("Sustainable Materials", f"{total_sustainable:.2f} kg")

    with col3:
        # Prominent display matching Excel red cell
        if sustainable_percentage >= threshold:
            st.success(f"✅ **{sustainable_percentage:.1f}%**")
            st.caption("Sustainable Material Content")
        else:
            st.error(f"❌ **{sustainable_percentage:.1f}%**")
            st.caption("Sustainable Material Content")

    with col4:
        if sustainable_percentage >= threshold:
            st.success("✅ KPI Met (≥25%)")
        else:
            gap = threshold - sustainable_percentage
            st.error(f"❌ {gap:.1f}% below EU requirement")

    # Store calculated percentage
    data['Sustainable Material Content'] = sustainable_percentage

    # Progress visualization
    st.markdown("#### Progress to Target")
    # Protect against NaN values
    safe_percentage = 0 if (sustainable_percentage is None or math.isnan(sustainable_percentage)) else sustainable_percentage
    safe_threshold = 25 if (threshold is None or math.isnan(threshold) or threshold <= 0) else threshold
    progress = min(safe_percentage / safe_threshold, 1.0)
    st.progress(progress)

    if sustainable_percentage < threshold:
        additional_needed = (threshold * total_weight_kg / 100) - total_sustainable
        st.info(f"💡 Need {additional_needed:.2f} kg more sustainable materials to meet threshold")

    # Detailed breakdown
    with st.expander("View Detailed Material Breakdown"):
        breakdown_data = []
        for material_name, weight in sustainable_weights.items():
            if total_weight_kg > 0:
                pct_total = (weight / total_weight_kg) * 100
                pct_sustainable = (weight / total_sustainable * 100) if total_sustainable > 0 else 0
            else:
                pct_total = 0
                pct_sustainable = 0

            breakdown_data.append({
                "Material Type": material_name,
                "Weight (kg)": f"{weight:.2f}",
                "% of Total Product": f"{pct_total:.2f}%",
                "% of Sustainable": f"{pct_sustainable:.2f}%"
            })

        breakdown_df = pd.DataFrame(breakdown_data)
        st.dataframe(breakdown_df, use_container_width=True)

        # Export option
        if breakdown_data:
            csv = breakdown_df.to_csv(index=False)
            st.download_button(
                "📥 Export Material Breakdown",
                csv,
                f"sustainable_materials_{datetime.now().strftime('%Y%m%d')}.csv",
                "text/csv"
            )

    # Compliance notes
    with st.expander("📋 Compliance and Documentation"):
        st.markdown("""
        **Documentation Requirements:**
        - Material source certificates
        - Recycled content declarations
        - Bio-based material certifications (FSC/PEFC)
        - Low-emission process verification

        **Compliance Notes:**
        - Must comply with EU Directive 2018/2001 for bio-based materials
        - Safety and quality standards must not be compromised
        - Technical performance must meet specifications
        - No increased waste generation allowed
        """)

    return data


# Waste Landfill Tab - Full Implementation
def render_waste_landfill_tab(current_values):
    """Render Waste to Landfill tab"""
    data = {}

    st.markdown("#### Operations: Waste to Landfill")

    # Show existing data preview for this category
    waste_fields = [
        "Site_Type",
        "Site_Location",
        "Waste_Treatment_Method",
        "UL_2799_Validation",
        "UL_Certificate_Number",
        "UL_Valid_Until"
    ]
    render_data_preview(current_values, waste_fields, "Waste Landfill")

    st.info("""
    **Why this KPI matters:** Supports ABB's "Zero Waste to Landfill" goal by ensuring that manufacturing avoids landfilling non-hazardous waste.

    **Definition:** Product assembled at an ABB site achieving the Group "Zero Waste to Landfill" target (SA-S-203 and ACOP SA-S-203-01).

    **Threshold:** Must meet ABB Group target.

    **Pass Condition:**
    - No non-hazardous waste is sent to a landfill, OR
    - Non-hazardous waste is sent to a landfill where there is **no alternative option** available within 100km
    """)

    # Site Assessment Method Selection
    st.markdown("##### Manufacturing Site Assessment")

    assessment_method = st.radio(
        "Choose your assessment method:",
        ["Simplified Site Selection", "Detailed Manual Entry", "Excel Upload"],
        horizontal=True,
        key="waste_assessment_method",
        help="Simplified: Select from ABB sites database | Detailed: Manual data entry | Excel: Upload waste data file"
    )

    if assessment_method == "Simplified Site Selection":
        render_simplified_site_selection(data, current_values)

    elif assessment_method == "Detailed Manual Entry":
        render_detailed_manual_entry(data, current_values)

    else:  # Excel Upload
        st.info("📁 Excel upload functionality for waste to landfill data will be implemented here")
        # Keep existing detailed manual entry as fallback for now
        render_detailed_manual_entry(data, current_values)

    # Waste scope clarification
    with st.expander("📋 Waste Scope Definition"):
        col1, col2 = st.columns(2)

        with col1:
            st.markdown("**Included in scope:**")
            for item in WASTE_INCLUSIONS:
                st.write(f"✅ {item}")

        with col2:
            st.markdown("**Excluded from scope:**")
            for item in WASTE_EXCLUSIONS:
                st.write(f"❌ {item}")

    st.markdown("---")

    # Only show detailed waste treatment assessment for non-simplified methods
    if assessment_method != "Simplified Site Selection":
        st.markdown("##### Waste Treatment Assessment")

        # Get current value and normalize abbreviated forms from old Excel files
        current_waste = get_string_value(current_values, 'Waste_Treatment_Method', 'Not Set')

        # Normalize abbreviated values to full form for UI display
        waste_abbreviation_map = {
            'NoNoHaWaSeLa': 'No non-hazardous waste is sent to a landfill',
            'NoHaWaSeLaAlDiMeEx': 'Non-hazardous waste is sent to a landfill, where there is no alternative option available within 100km of a facility'
        }
        if current_waste in waste_abbreviation_map:
            current_waste = waste_abbreviation_map[current_waste]

        # All 3 waste treatment options:
        # 1. No waste to landfill = KPI MET
        # 2. Waste to landfill, NO alternative within 100km = KPI MET
        # 3. Waste to landfill, WITH alternative within 100km = KPI NOT MET
        waste_options = [
            "Not Set",
            "No non-hazardous waste is sent to a landfill",
            "Non-hazardous waste is sent to a landfill, where there is no alternative option available within 100km of a facility",
            "Non-hazardous waste is sent to a landfill, where there IS an alternative option available within 100km of a facility"
        ]

        try:
            waste_index = waste_options.index(current_waste)
        except ValueError:
            waste_index = 0

        waste_treatment = st.radio(
            "Select the non-hazardous waste treatment situation:",
            options=waste_options,
            index=waste_index,
            key="waste_treatment_radio",
            help="Please select your site's waste treatment status"
        )

        # Always save waste treatment, even if "Not Set"
        # "Not Set" needs to be saved as empty string so change detection works
        # (allows user to clear previously set values)
        if waste_treatment == "Not Set":
            data['Waste_Treatment_Method'] = ''  # Empty string = not set (allows clearing previous value)
        else:
            # Save in full description format (not abbreviated)
            data['Waste_Treatment_Method'] = waste_treatment

    # UL Validation
    st.markdown("##### Third-Party Validation")

    current_ul = get_string_value(current_values, 'UL_2799_Validation', 'Not Set')
    ul_options = ["Not Set", "Yes", "No"]
    try:
        ul_index = ul_options.index(current_ul)
    except ValueError:
        ul_index = 0

    ul_validation = st.selectbox(
        "UL 2799 Zero Waste To Landfill Validation available?",
        options=ul_options,
        index=ul_index,
        key="ul_validation"
    )

    if ul_validation != "Not Set":
        data['UL_2799_Validation'] = ul_validation

    if ul_validation == "Yes":
        col1, col2 = st.columns(2)
        with col1:
            ul_cert_number = st.text_input(
                "UL Certificate Number",
                value=get_string_value(current_values, 'UL_Certificate_Number', ''),
                key="ul_cert_number"
            )
            if ul_cert_number:
                data['UL_Certificate_Number'] = ul_cert_number

        with col2:
            current_date = get_string_value(current_values, 'UL_Valid_Until', '')
            ul_valid_until = st.date_input(
                "Valid Until",
                value=pd.to_datetime(current_date).date() if current_date else None,
                key="ul_valid_until"
            )
            if ul_valid_until:
                data['UL_Valid_Until'] = ul_valid_until.strftime('%Y-%m-%d')

    # KPI Evaluation
    st.markdown("---")
    st.markdown("#### KPI Evaluation: Zero Waste to Landfill")

    # Determine KPI status based on assessment method
    # Define valid values for KPI met:
    # - No waste to landfill = KPI MET
    # - Waste to landfill but NO alternative within 100km = KPI MET
    # - Waste to landfill WITH alternative within 100km = KPI NOT MET
    kpi_met_values = [
        "No non-hazardous waste is sent to a landfill",
        "NoNoHaWaSeLa",  # Abbreviated form
        "Non-hazardous waste is sent to a landfill, where there is no alternative option available within 100km of a facility",
        "NoHaWaSeLaAlDiMeEx"  # Abbreviated form
    ]

    if assessment_method == "Simplified Site Selection":
        # For simplified method, calculate KPI status based on waste treatment
        # Don't fall back to Excel data - if user is in Simplified mode without sites, treat as "not evaluated"
        waste_treatment = data.get('Waste_Treatment_Method', '')
        # Empty string or "Not Set" means not evaluated
        if waste_treatment in ['', 'Not Set', None]:
            kpi_met = False
            kpi_status = "not_evaluated"
        else:
            kpi_met = waste_treatment in kpi_met_values
            kpi_status = "evaluated"
    else:
        # For detailed method, determine based on waste treatment selection
        waste_treatment = data.get('Waste_Treatment_Method', 'Not Set')
        if waste_treatment == "Not Set":
            kpi_met = False
            kpi_status = "not_evaluated"
        else:
            kpi_met = waste_treatment in kpi_met_values
            kpi_status = "evaluated"

    # Display evaluation
    col1, col2, col3 = st.columns(3)

    with col1:
        if kpi_status == "not_evaluated":
            st.warning("⚠️ **Not Evaluated**")
            st.caption("Please select waste treatment")
        elif kpi_met:
            st.success("✅ **KPI Met**")
            st.caption("Zero waste to landfill achieved")
        else:
            st.error("❌ **KPI Not Met**")
            st.caption("Waste sent to landfill")

    with col2:
        # UL validation display
        if ul_validation == "Yes":
            st.success("✅ UL Certified")
            st.caption("Third-party validated")
        elif ul_validation == "No":
            st.warning("⚠️ Not UL Certified")
            st.caption("Consider validation")
        else:
            st.info("❓ UL Status Unknown")

    with col3:
        # Overall status
        if kpi_status == "not_evaluated":
            st.info("📋 **Pending**")
            st.caption("Complete assessment")
        elif kpi_met and ul_validation == "Yes":
            st.success("🏆 **Excellent**")
            st.caption("Validated zero waste")
        elif kpi_met:
            st.success("✅ **Good**")
            st.caption("Consider UL validation")
        else:
            st.error("⚠️ **Action Required**")
            st.caption("Reduce landfill waste")

    # Link to ABB waste data
    st.info("""
    📊 **Note:** Information on "Non-hazardous waste to landfill" for all ABB manufacturing sites
    can be found in the Group sustainability database. Check conformity of this Waste KPI against
    site-specific data.
    """)

    return data


def render_simplified_site_selection(data, current_values):
    """Render simplified site selection using ABB sites database"""
    from snowflake.snowpark.context import get_active_session

    # Check if user is admin for debug messages
    is_admin = is_effective_admin()

    # Load the ABB sites database from Snowflake
    try:
        session = get_active_session()
        sites_query = f"""
        SELECT
            COUNTRY,
            SITE_NAME,
            LEAD_BA,
            LEAD_DIVISION,
            ZERO_WASTE_TO_LANDFILL_FULFILLED
        FROM {DATABASE_TABLES["abb_sites_waste"]}
        WHERE IS_ACTIVE = TRUE
        ORDER BY COUNTRY, SITE_NAME
        """
        sites_df = session.sql(sites_query).to_pandas()

        st.markdown("**Select Manufacturing Sites**")
        st.caption("Choose all sites where your product is manufactured from the ABB global sites database")

        # Get current identifier to check if waste sites belong to this item
        # For GPID: use "GP ID", for CID: use "CID"
        current_identifier = (
            get_string_value(current_values, 'GP ID', '') or
            get_string_value(current_values, 'CID', '') or
            get_string_value(current_values, 'IDENTIFIER', '')
        )
        waste_sites_identifier = st.session_state.get('waste_sites_identifier', '')

        # Initialize session state for selected sites
        needs_reload = False
        if 'selected_waste_sites' not in st.session_state:
            st.session_state.selected_waste_sites = []
            needs_reload = True
        elif waste_sites_identifier != current_identifier:
            # Different item - need to reload
            needs_reload = True

        # Load saved waste sites from database if needed
        if needs_reload and current_identifier:
            # Try to load from saved Waste_Sites_Details (JSON format - new format)
            raw_sites = current_values.get('Waste_Sites_Details')
            site_location_field = current_values.get('Site_Location', '')

            # Collect debug info but don't display yet
            debug_messages = []
            if is_admin:
                debug_messages.append(('info', f"Loading waste sites for {current_identifier}"))
                debug_messages.append(('info', f"Waste_Sites_Details type: {type(raw_sites).__name__ if raw_sites else 'None'}"))
                debug_messages.append(('info', f"Site_Location value: {site_location_field}"))
                if raw_sites:
                    debug_messages.append(('code', f"Waste_Sites_Details preview: {str(raw_sites)[:300]}"))

            sites_to_load = []
            if raw_sites:
                if isinstance(raw_sites, list):
                    # Already a list (direct from Snowflake VARIANT)
                    sites_to_load = raw_sites
                    if is_admin:
                        debug_messages.append(('success', f"Loaded {len(sites_to_load)} sites from VARIANT"))
                elif isinstance(raw_sites, str):
                    # String - try to parse as JSON
                    try:
                        sites_to_load = json.loads(raw_sites)
                        if is_admin:
                            debug_messages.append(('success', f"Parsed {len(sites_to_load)} sites from JSON string"))
                    except (json.JSONDecodeError, TypeError) as e:
                        if is_admin:
                            debug_messages.append(('error', f"Failed to parse JSON: {e}"))
                        sites_to_load = []
            else:
                # Fallback: Try to reconstruct from old format (Site_Location string)
                site_location = current_values.get('Site_Location', '')
                if is_admin:
                    debug_messages.append(('info', f"Fallback - Site_Location: {site_location}"))

                if site_location and site_location != 'Not Set':
                    # Parse site names - check for pipe separator first (new format), then comma (old format)
                    if ' | ' in site_location:
                        site_names = [name.strip() for name in site_location.split(' | ') if name.strip()]
                        if is_admin:
                            debug_messages.append(('info', f"Using pipe separator - Parsed site names: {site_names}"))
                    else:
                        site_names = [name.strip() for name in site_location.split(',') if name.strip()]
                        if is_admin:
                            debug_messages.append(('warning', f"Using comma separator (old format) - Parsed site names: {site_names}"))
                            debug_messages.append(('caption', "Note: Comma separator may fail for site names containing commas. Re-save to use new pipe separator."))

                    # Look up each site in the database to get full details
                    for site_name in site_names:
                        matching_site = sites_df[sites_df['SITE_NAME'] == site_name]
                        if not matching_site.empty:
                            site_row = matching_site.iloc[0]
                            sites_to_load.append({
                                'site_name': site_row['SITE_NAME'],
                                'country': site_row['COUNTRY'],
                                'lead_ba': site_row['LEAD_BA'],
                                'lead_division': site_row['LEAD_DIVISION'],
                                'status': site_row['ZERO_WASTE_TO_LANDFILL_FULFILLED']
                            })
                            if is_admin:
                                debug_messages.append(('success', f"Found site: {site_name}"))
                        else:
                            if is_admin:
                                debug_messages.append(('warning', f"Site not found in DB: {site_name}"))

            st.session_state.selected_waste_sites = sites_to_load if sites_to_load else []
            st.session_state.waste_sites_identifier = current_identifier

            if is_admin:
                debug_messages.append(('success', f"Final loaded sites: {len(st.session_state.selected_waste_sites)}"))
                if st.session_state.selected_waste_sites:
                    site_list = '\n'.join([f"  • {site.get('site_name', 'Unknown')}" for site in st.session_state.selected_waste_sites])
                    debug_messages.append(('text', site_list))

            # Display debug info in collapsible expander (collapsed by default)
            if is_admin and debug_messages:
                with st.expander("🔧 [ADMIN ONLY] Site Loading Debug Info", expanded=False):
                    for msg_type, msg_content in debug_messages:
                        if msg_type == 'success':
                            st.success(msg_content)
                        elif msg_type == 'warning':
                            st.warning(msg_content)
                        elif msg_type == 'error':
                            st.error(msg_content)
                        elif msg_type == 'info':
                            st.info(msg_content)
                        elif msg_type == 'code':
                            st.code(msg_content)
                        elif msg_type == 'caption':
                            st.caption(msg_content)
                        else:
                            st.write(msg_content)

                    # Additional debug: Show what's in session state vs what was loaded
                    st.markdown("---")
                    st.markdown("**Session State Check:**")
                    st.write(f"Number of sites in session state: {len(st.session_state.selected_waste_sites)}")
                    if st.session_state.selected_waste_sites:
                        st.write("Sites in session state:")
                        for i, site in enumerate(st.session_state.selected_waste_sites, 1):
                            st.write(f"{i}. {site.get('site_name', 'Unknown')}")

        # Create searchable options with country, division, and status indicators
        site_options = []
        site_lookup = {}  # Map display text to site data for quick lookup

        for _, row in sites_df.iterrows():
            # Add visual status indicator to dropdown
            raw_status = row['ZERO_WASTE_TO_LANDFILL_FULFILLED']
            status_indicator = '✅' if raw_status == 'OK' else '❌'

            option_text = f"{status_indicator} {row['SITE_NAME']} ({row['COUNTRY']}) - {row['LEAD_DIVISION']}"
            site_data = {
                'display': option_text,
                'site_name': row['SITE_NAME'],
                'country': row['COUNTRY'],
                'lead_ba': row['LEAD_BA'],
                'lead_division': row['LEAD_DIVISION'],
                'status': raw_status
            }
            site_options.append(option_text)
            site_lookup[option_text] = site_data

        # Site selection dropdown with auto-add
        st.markdown("💡 **Tip:** ✅ = ZWL Qualified | ❌ = Not ZWL Qualified | Sites are automatically added when selected")

        selected_display = st.selectbox(
            "Search and select a manufacturing site:",
            options=["-- Select a site to add --"] + site_options,
            key="site_selector_auto"
        )

        # Auto-add site when selected (not the placeholder)
        if selected_display != "-- Select a site to add --":
            site_to_add = site_lookup[selected_display]

            # Check if site is already added
            already_added = any(
                site['site_name'] == site_to_add['site_name']
                for site in st.session_state.selected_waste_sites
            )

            if not already_added:
                st.session_state.selected_waste_sites.append(site_to_add)
                st.success(f"✅ Added: {site_to_add['site_name']}")
                st.rerun()
            else:
                st.info(f"ℹ️ {site_to_add['site_name']} is already in your list")

        # Display selected sites table
        if st.session_state.selected_waste_sites:
            st.markdown("#### 📋 Selected Manufacturing Sites")

            # Create dataframe for display with visual status indicators
            display_data = []
            for site in st.session_state.selected_waste_sites:
                # Map status to visual indicator
                raw_status = site['status']
                if raw_status == 'OK':
                    status_display = '✅ ZWL Qualified'
                elif raw_status == 'NOT OK':
                    status_display = '❌ Not ZWL Qualified'
                else:
                    # Handle any other status values
                    status_display = f"⚠️ {raw_status}"

                display_data.append({
                    'Site Name': site['site_name'],
                    'Country': site['country'],
                    'Lead BA': site['lead_ba'],
                    'Lead Division': site['lead_division'],
                    'Status': status_display
                })

            selected_df = pd.DataFrame(display_data)

            # Configure column display
            column_config = {
                'Site Name': st.column_config.TextColumn('Site Name', width="large"),
                'Country': st.column_config.TextColumn('Country', width="medium"),
                'Lead BA': st.column_config.TextColumn('Lead BA', width="small"),
                'Lead Division': st.column_config.TextColumn('Lead Division', width="medium"),
                'Status': st.column_config.TextColumn('Waste Status', width="medium")
            }

            st.dataframe(
                selected_df,
                column_config=column_config,
                use_container_width=True,
                hide_index=True
            )

            # Remove site functionality
            cols = st.columns([1, 1, 3])
            with cols[0]:
                if st.button("🗑️ Clear All"):
                    st.session_state.selected_waste_sites = []
                    st.rerun()

            with cols[1]:
                # Auto-remove on selection (consistent with auto-add UX)
                site_names = [site['site_name'] for site in st.session_state.selected_waste_sites]
                site_to_remove = st.selectbox(
                    "Remove site:",
                    options=["-- Select a site to remove --"] + site_names,
                    key="site_remover"
                )

                # Auto-remove when a site is selected
                if site_to_remove and site_to_remove != "-- Select a site to remove --":
                    st.session_state.selected_waste_sites = [
                        site for site in st.session_state.selected_waste_sites
                        if site['site_name'] != site_to_remove
                    ]
                    # Clear the selectbox state to prevent rerun issues
                    if 'site_remover' in st.session_state:
                        del st.session_state.site_remover
                    st.success(f"🗑️ Removed: {site_to_remove}")
                    st.rerun()

            # Overall assessment
            st.markdown("#### 🎯 Overall Zero Waste Assessment")

            ok_sites = sum(1 for site in st.session_state.selected_waste_sites if site['status'] == 'OK')
            not_ok_sites = len(st.session_state.selected_waste_sites) - ok_sites
            all_sites_ok = not_ok_sites == 0 and len(st.session_state.selected_waste_sites) > 0

            col1, col2, col3 = st.columns(3)

            with col1:
                st.metric("Total Sites", len(st.session_state.selected_waste_sites))

            with col2:
                st.metric("Sites with Zero Waste", ok_sites, delta=None)

            with col3:
                if all_sites_ok:
                    st.success("✅ **KPI Met**")
                    st.caption("All sites achieve zero waste")
                    kpi_met = True
                elif len(st.session_state.selected_waste_sites) == 0:
                    st.warning("⚠️ **No Sites Selected**")
                    st.caption("Please select manufacturing sites")
                    kpi_met = False
                else:
                    st.error("❌ **KPI Not Met**")
                    st.caption(f"{not_ok_sites} site(s) send waste to landfill")
                    kpi_met = False

            # Store data for saving
            site_names = [site['site_name'] for site in st.session_state.selected_waste_sites]
            data['Site_Location'] = ' | '.join(site_names)  # Use pipe separator to avoid issues with commas in site names
            data['Site_Type'] = 'ABB sites'
            data['Waste_Treatment_Method'] = "No non-hazardous waste is sent to a landfill" if all_sites_ok else "Non-hazardous waste is sent to a landfill"
            # Save full site details as JSON for proper reload
            data['Waste_Sites_Details'] = json.dumps(st.session_state.selected_waste_sites)
            # Note: kpi_met is used for display only, not saved to database

            # Debug: Show what will be saved (admin only)
            if is_admin:
                with st.expander("🔧 [ADMIN ONLY] Data Ready for Save", expanded=False):
                    st.write(f"**Site_Location:** {data['Site_Location']}")
                    st.write(f"**Site_Type:** {data['Site_Type']}")
                    st.write(f"**Waste_Treatment_Method:** {data['Waste_Treatment_Method']}")
                    st.write(f"**Number of sites in Waste_Sites_Details:** {len(st.session_state.selected_waste_sites)}")
                    st.caption("This data will be saved when you click 'Save Changes' button")

            # Display site details if any not OK
            if not_ok_sites > 0:
                with st.expander(f"⚠️ {not_ok_sites} Site(s) Requiring Attention"):
                    for site in st.session_state.selected_waste_sites:
                        if site['status'] != 'OK':
                            st.warning(f"🏭 **{site['site_name']}** ({site['country']}) - {site['lead_division']}")
                            st.caption("This site currently sends waste to landfill")

        else:
            # No sites selected - don't preserve Excel data, treat as "not evaluated"
            # If user wants to keep previous waste treatment status, they should select the sites
            # or use Detailed Manual Entry mode
            current_waste_method = get_string_value(current_values, 'Waste_Treatment_Method', '')

            if current_waste_method and current_waste_method != 'Not Set':
                # Show that there was a previous value, but don't preserve it
                waste_abbreviation_map = {
                    'NoNoHaWaSeLa': 'No non-hazardous waste is sent to a landfill',
                    'NoHaWaSeLaAlDiMeEx': 'Non-hazardous waste is sent to a landfill, where there is no alternative option available within 100km of a facility'
                }
                display_waste_method = waste_abbreviation_map.get(current_waste_method, current_waste_method)

                st.warning(f"⚠️ **Previous waste status:** {display_waste_method}\n\n"
                        "**Action required:** Select manufacturing sites above to assess waste treatment, "
                        "or switch to **'Detailed Manual Entry'** if you don't have site information.\n\n"
                        "**Note:** Leaving this blank will result in KPI3 being **not evaluated**.")
                # Don't preserve the value - leave blank to indicate "not evaluated"
                data['Waste_Treatment_Method'] = ''
                data['Site_Location'] = ''
                data['Site_Type'] = ''
            else:
                # No existing value - prompt for input
                st.info("👆 Select manufacturing sites above to begin assessment, or switch to **'Detailed Manual Entry'** if you don't have site information.")
                data['Site_Location'] = ''
                data['Site_Type'] = ''
                data['Waste_Treatment_Method'] = ''

    except Exception as e:
        st.error(f"❌ Error loading ABB sites database from Snowflake: {str(e)}")
        st.info("Please contact system administrator if this issue persists.")

        # Fallback: Show basic manual entry option
        st.warning("Using fallback manual entry mode")
        data['Site_Location'] = st.text_input(
            "Site Name (manual entry)",
            value=get_string_value(current_values, 'Site_Location', ''),
            placeholder="Enter site name manually",
            key="manual_site_fallback"
        )
        data['Site_Type'] = 'Manual entry'
        data['Waste_Treatment_Method'] = ''


def render_detailed_manual_entry(data, current_values):
    """Render detailed manual entry (original implementation)"""
    col1, col2 = st.columns(2)

    with col1:
        current_site_type = get_string_value(current_values, 'Site_Type', 'ABB-owned site')
        site_type_options = ["ABB-owned site", "ABB-leased site", "Third-party supplier", "Multiple sites"]
        try:
            site_type_index = site_type_options.index(current_site_type)
        except ValueError:
            site_type_index = 0

        site_type = st.selectbox(
            "Primary Assembly Site Type",
            options=site_type_options,
            index=site_type_index,
            key="site_type_detailed"
        )
        data['Site_Type'] = site_type

        if site_type == "Third-party supplier":
            st.warning("Contact supplier for their waste management practices")

    with col2:
        # Support for multiple site names
        st.markdown("**Site Location(s)**")
        site_input_method = st.radio(
            "Input method",
            ["Single Site", "Multiple Sites"],
            horizontal=True,
            key="site_input_method_detailed"
        )

        if site_input_method == "Single Site":
            site_location = st.text_input(
                "Site Name/Location",
                value=get_string_value(current_values, 'Site_Location', ''),
                placeholder="e.g., Zurich Manufacturing",
                key="site_location_single_detailed"
            )
            data['Site_Location'] = site_location

        else:  # Multiple Sites
            current_locations = get_string_value(current_values, 'Site_Location', '')
            site_locations_text = st.text_area(
                "Site Names/Locations (one per line)",
                value=current_locations.replace(', ', '\n') if current_locations else '',
                placeholder="Zurich Manufacturing\nBerlin Assembly\nMilan Warehouse",
                height=100,
                key="site_locations_multiple_detailed"
            )

            if site_locations_text:
                # Parse and clean site names
                sites = [s.strip() for s in site_locations_text.split('\n') if s.strip()]
                # Store as comma-separated string
                site_location = ', '.join(sites)
                data['Site_Location'] = site_location

                # Show parsed sites
                st.caption(f"📍 {len(sites)} site(s): {site_location}")
            else:
                data['Site_Location'] = ''


# Packaging Tab - Full Implementation
def import_packaging_from_excel(file):
    """Import packaging list from Excel with flexible column name mapping (following same pattern as parts import)"""
    try:
        # Check if user is admin (for debug output)
        is_admin = is_effective_admin()

        # Reset file pointer to beginning (in case it was read before)
        if hasattr(file, 'seek'):
            file.seek(0)

        # Check how many sheets the Excel file has
        excel_file = pd.ExcelFile(file)
        available_sheets = excel_file.sheet_names

        df = None
        sheet_used = None

        if len(available_sheets) == 1:
            # Only one sheet - use it regardless of name
            sheet_used = available_sheets[0]
            df = pd.read_excel(file, sheet_name=sheet_used)
        else:
            # Multiple sheets - try common names
            sheet_names_to_try = ['Packaging_List', 'Packaging List', 'packaging_list', 'packaging list', 'PackagingList', 'Sheet1']
            for sheet_name in sheet_names_to_try:
                if sheet_name in available_sheets:
                    df = pd.read_excel(file, sheet_name=sheet_name)
                    sheet_used = sheet_name
                    break

            if df is None:
                # None of the common names found
                st.error(f"❌ Could not find packaging list sheet in multi-sheet Excel file.")
                st.error(f"Available sheets: {', '.join(available_sheets)}")
                st.info("💡 **Option 1:** Upload Excel file with only ONE sheet (any name works)\n\n"
                       "💡 **Option 2:** Name your packaging sheet: 'Packaging_List' or 'Packaging List'")
                return None

        # Debug: Show what was actually read from Excel
        if is_admin:
            st.info(f"🔧 **[ADMIN ONLY]** 📄 Read Excel file: {file.name if hasattr(file, 'name') else 'unknown'}")
            st.info(f"🔧 **[ADMIN ONLY]** 📄 Sheet used: '{sheet_used}'")
            st.info(f"🔧 **[ADMIN ONLY]** 📊 Excel contains {len(df)} rows, {len(df.columns)} columns")
            st.info(f"🔧 **[ADMIN ONLY]** 📋 Column names: {list(df.columns)}")

        # Column name mapping - accepts multiple variations
        column_mapping = {
            'code': ['code', 'code/id', 'id', 'item code', 'packaging code'],
            'material': ['material', 'material type', 'material_type', 'pkg_material'],
            'description': ['description', 'desc', 'details', 'item description'],
            'supplier': ['supplier', 'supplier name', 'vendor'],
            'quantity': ['quantity', 'qty', 'count', 'number of units'],
            'unit_weight': ['unit weight', 'unit_weight', 'weight per unit', 'unit mass', 'weight [g]', 'weight (g)', 'weight [kg]'],
            'sustainable_type': ['sustainable type', 'sustainable_type', 'sustainability type', 'type', 'certification'],
            'sustainable_pct': ['sustainable %', 'sustainable_pct', 'sustainable percentage', '% sustainable', 'sustainability %']
        }

        # Normalize column names (lowercase, strip whitespace)
        df.columns = [str(col).lower().strip() for col in df.columns]

        # Map flexible column names to standard names and track original names
        renamed_columns = {}
        original_weight_column = None
        for standard_name, variations in column_mapping.items():
            for col in df.columns:
                if col in variations:
                    renamed_columns[col] = standard_name
                    # Track original unit_weight column name to detect unit
                    if standard_name == 'unit_weight':
                        original_weight_column = col
                    break

        # Rename columns
        df.rename(columns=renamed_columns, inplace=True)

        # Auto-detect unit from column name and convert kg to grams
        if original_weight_column and ('[kg]' in original_weight_column or '(kg)' in original_weight_column):
            df['unit_weight'] = df['unit_weight'] * 1000  # Convert kg to grams
            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** ⚖️ Detected kg unit in column '{original_weight_column}' - converting to grams (×1000)")

        # Validate required columns (after mapping)
        required_columns = ['material', 'quantity', 'unit_weight', 'sustainable_type', 'sustainable_pct']
        missing_columns = [col for col in required_columns if col not in df.columns]

        if missing_columns:
            st.error(f"❌ Missing required columns: {', '.join(missing_columns)}")
            st.info("💡 Required columns:\n" +
                   "- Material: 'material', 'material type'\n" +
                   "- Quantity: 'quantity', 'qty'\n" +
                   "- Unit Weight: 'unit weight', 'weight [g]' (in grams)\n" +
                   "- Sustainable Type: 'sustainable type', 'certification'\n" +
                   "- Sustainable %: 'sustainable %', 'sustainable percentage'")
            logger.error("Excel file missing required columns after mapping",
                        missing_columns=missing_columns,
                        available_columns=list(df.columns))
            return None

        # Keep required and optional columns
        columns_to_keep = ['code', 'material', 'description', 'supplier', 'quantity', 'unit_weight', 'sustainable_type', 'sustainable_pct']
        available_columns = [col for col in columns_to_keep if col in df.columns]
        df = df[available_columns]

        packaging_list = df.to_dict('records')

        # Check if file is empty
        if not packaging_list:
            st.warning("⚠️ Excel file contains no packaging items. Please add items to the file.")
            logger.warning("Imported Excel file contains no packaging items")
            return []

        # Process each packaging item
        for idx, item in enumerate(packaging_list):
            # Set optional fields to empty string if missing
            item.setdefault('code', '')
            item.setdefault('description', '')
            item.setdefault('supplier', '')

            # Validate required numeric fields
            try:
                item['quantity'] = int(item['quantity'])
                item['unit_weight'] = float(item['unit_weight'])
                item['sustainable_pct'] = float(item['sustainable_pct'])
            except (ValueError, TypeError) as e:
                st.error(f"❌ Invalid number format in row {idx + 2}: {str(e)}")
                return None

            # Validate quantity and weight are positive
            if item['quantity'] <= 0:
                st.error(f"❌ Quantity must be > 0 in row {idx + 2}")
                return None
            if item['unit_weight'] <= 0:
                st.error(f"❌ Unit weight must be > 0 in row {idx + 2}")
                return None

            # Validate sustainable percentage
            if not (0 <= item['sustainable_pct'] <= 100):
                st.error(f"❌ Sustainable % must be between 0-100 in row {idx + 2}")
                return None

            # Calculate total and sustainable weight (stored in grams)
            item['total_weight'] = item['quantity'] * item['unit_weight']
            item['sustainable_weight'] = item['total_weight'] * item['sustainable_pct'] / 100

        # Debug: Show imported packaging items
        if is_admin:
            item_labels = [p.get('code', p.get('material', 'Unknown')) for p in packaging_list]
            st.info(f"🔧 **[ADMIN ONLY]** ✅ Parsed {len(packaging_list)} packaging items from Excel: {', '.join(item_labels)}")

        # Don't show success message here - will be shown after user confirms append/replace
        return packaging_list
    except (KeyError, TypeError, ValueError) as e:
        logger.error("Failed to import packaging list from Excel", exception=e, file_name=file.name if hasattr(file, 'name') else 'unknown')
        st.error(f"❌ Invalid packaging list format. Please check the Excel file structure.")
        return None
    except Exception as e:
        logger.error("Unexpected error importing packaging list", exception=e, file_name=file.name if hasattr(file, 'name') else 'unknown')
        st.error(f"❌ Failed to import packaging list: {str(e)}")
        return None


def render_packaging_tab(current_values):
    """Render Packaging tab with full packaging component management"""
    data = {}

    st.markdown("#### Packaging: Sustainable Material Content in Packaging")

    # Show existing data preview for this category
    packaging_fields = [
        "Primary_Transport_Mode",
        "Main_Packaging_Supplier",
        "Packaging_Total_Weight",
        "Packaging_Sustainable_Percentage",
        "Sustainable Material Content in Packaging Threshold"
    ]
    render_data_preview(current_values, packaging_fields, "Packaging")

    st.info("""
    **Why this KPI matters:** Reduces waste and emissions from packaging materials through certified, recycled, and renewable content.

    **Definition:** Percentage of sustainable material in outbound packaging (FSC, PEFC, recycled plastics, low-emission metals).

    **Threshold:** ≥ 65%.

    **Pass Condition:** Sustainable Packaging ≥ 65%.
    """)

    # Transport and supplier information
    st.markdown("##### Logistics Information")

    col1, col2 = st.columns(2)

    with col1:
        current_transport = get_string_value(current_values, 'Primary_Transport_Mode', TRANSPORT_MODES[0])
        try:
            transport_index = TRANSPORT_MODES.index(current_transport)
        except ValueError:
            transport_index = 0

        primary_transport = st.selectbox(
            "Primary Transport Mode",
            options=TRANSPORT_MODES,
            index=transport_index,
            key="primary_transport",
            help="Select the most used type of logistics for this product"
        )
        data['Primary_Transport_Mode'] = primary_transport

    with col2:
        has_multiple_suppliers = st.checkbox(
            "Multiple packaging suppliers?",
            key="multiple_suppliers"
        )

        if has_multiple_suppliers:
            main_supplier = st.text_input(
                "Main Supplier (>50% of quantity)",
                value=get_string_value(current_values, 'Main_Packaging_Supplier', ''),
                key="main_supplier"
            )
            data['Main_Packaging_Supplier'] = main_supplier

    # Fixed threshold per EU Taxonomy - no exceptions
    packaging_threshold = 65.0

    # Display threshold requirement prominently
    st.error("🔒 **Mandatory Threshold: 65% Sustainable Packaging Content**")
    st.caption("Fixed requirement per EU Taxonomy - applies to all Business Areas with no exceptions")

    # Store the fixed threshold
    data['Sustainable Material Content in Packaging Threshold'] = packaging_threshold

    st.markdown("---")

    # Track current identifier to detect when user switches products
    current_identifier = get_string_value(current_values, 'IDENTIFIER', '') or get_string_value(current_values, 'CID', '')

    # Initialize or reload packaging list when identifier changes
    if 'packaging_list' not in st.session_state or st.session_state.get('packaging_list_identifier') != current_identifier:
        # Try to load from saved data if available
        saved_packaging = get_string_value(current_values, 'packaging_details', '')
        if saved_packaging:
            try:
                st.session_state.packaging_list = json.loads(saved_packaging)
            except (json.JSONDecodeError, TypeError):
                st.session_state.packaging_list = []
        else:
            st.session_state.packaging_list = []

        # Remember which identifier this packaging list belongs to
        st.session_state.packaging_list_identifier = current_identifier

    # Add new packaging item with enhanced categories
    st.markdown("##### Add Packaging Component")

    # Unit selector for packaging weights (outside expander so it's always visible)
    st.markdown("**Weight Unit Selection:**")

    # Initialize default unit in session state if not set
    if 'packaging_mass_unit' not in st.session_state:
        st.session_state.packaging_mass_unit = "kg (kilograms)"  # Default to kg for heavy packaging

    packaging_mass_unit = st.radio(
        "Select unit for weight entry and display",
        options=["g (grams)", "kg (kilograms)", "t (metric tons)"],
        horizontal=True,
        key="packaging_mass_unit",
        help="Choose the most convenient unit for your packaging. All values are stored in grams internally."
    )

    # Extract unit abbreviation
    pkg_unit_abbr = packaging_mass_unit.split()[0]  # Gets "g", "kg", or "t"

    # Conversion factors to grams
    pkg_unit_to_grams = {
        "g": 1,
        "kg": 1000,
        "t": 1000000
    }
    pkg_conversion_factor = pkg_unit_to_grams[pkg_unit_abbr]

    with st.expander("➕ Add New Packaging Item", expanded=True):
        col1, col2, col3 = st.columns([1, 1, 1])

        with col1:
            pkg_code = st.text_input("Code/ID", key="new_pkg_code", help="Required: Unique identifier for this packaging component")
            pkg_material = st.selectbox("Material Type", options=PACKAGING_MATERIALS, key="new_pkg_material", help="Required: Select the material type")
            pkg_quantity = st.number_input("Quantity", min_value=0, step=1, key="new_pkg_quantity", help="Required: Number of units")

        with col2:
            pkg_description = st.text_input("Description", key="new_pkg_description", help="Optional: Detailed description")
            pkg_supplier = st.text_input("Supplier", key="new_pkg_supplier", help="Optional: Supplier name")
            pkg_unit_weight_input = st.number_input(
                f"Unit Weight ({pkg_unit_abbr})",
                min_value=0.0,
                step=0.1 if pkg_unit_abbr == "g" else (0.001 if pkg_unit_abbr == "kg" else 0.000001),
                key="new_pkg_unit_weight",
                format="%.6f" if pkg_unit_abbr == "t" else ("%.3f" if pkg_unit_abbr == "kg" else "%.1f"),
                help="Required: Weight per unit"
            )
            # Convert to grams for internal use
            pkg_unit_weight = pkg_unit_weight_input * pkg_conversion_factor

        with col3:
            pkg_sustainable_type = st.selectbox(
                "Sustainable Type",
                options=SUSTAINABLE_PACKAGING_TYPES,
                key="new_pkg_sustainable_type"
            )

            # Automatically set percentage based on sustainable type
            if pkg_sustainable_type == "Not sustainable":
                pkg_sustainable_pct = 0.0
                st.info("0% sustainable")
            elif is_fully_sustainable(pkg_sustainable_type):
                # FSC 100% materials are automatically 100% sustainable
                pkg_sustainable_pct = 100.0
                st.success("✅ 100% sustainable (FSC 100%)")
            else:
                # For all other sustainable types, user must specify percentage
                pkg_sustainable_pct = st.number_input(
                    "% Sustainable Material*",
                    min_value=0.0,
                    max_value=100.0,
                    value=50.0,  # Default to 50%
                    step=1.0,
                    key="new_pkg_sustainable_pct",
                    help="Specify the percentage of sustainable material (depends on your packaging supplier)"
                )
                if pkg_sustainable_pct > 0:
                    st.caption(f"📊 {pkg_sustainable_pct}% sustainable content")

        # Calculate metrics (in grams internally)
        total_weight = pkg_quantity * pkg_unit_weight
        sustainable_weight = total_weight * pkg_sustainable_pct / 100

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            # Display in selected unit
            total_weight_display = total_weight / pkg_conversion_factor
            pkg_format_str = ".6f" if pkg_unit_abbr == "t" else (".3f" if pkg_unit_abbr == "kg" else ".1f")
            st.metric("Total Weight", f"{total_weight_display:{pkg_format_str}} {pkg_unit_abbr}")
        with col2:
            # Display in selected unit
            sustainable_weight_display = sustainable_weight / pkg_conversion_factor
            st.metric("Sustainable Weight", f"{sustainable_weight_display:{pkg_format_str}} {pkg_unit_abbr}")
        with col3:
            st.metric("% Sustainable", f"{pkg_sustainable_pct:.0f}%")
        with col4:
            if st.button("Add Item", type="primary"):
                # Code/ID is optional - only require material, quantity, and unit weight
                if pkg_material and pkg_quantity > 0 and pkg_unit_weight > 0:
                    st.session_state.packaging_list.append({
                        'code': pkg_code,  # Optional - can be empty string
                        'material': pkg_material,
                        'description': pkg_description,
                        'supplier': pkg_supplier,
                        'quantity': pkg_quantity,
                        'unit_weight': pkg_unit_weight,
                        'sustainable_type': pkg_sustainable_type,
                        'sustainable_pct': pkg_sustainable_pct,
                        'total_weight': total_weight,
                        'sustainable_weight': sustainable_weight
                    })
                    # Show code if provided, otherwise show material
                    item_label = pkg_code if pkg_code else pkg_material
                    st.success(f"✅ Added: {item_label}")
                    st.rerun()
                else:
                    # More specific error message (Code/ID is optional)
                    missing_fields = []
                    if not pkg_material:
                        missing_fields.append("Material Type")
                    if pkg_quantity <= 0:
                        missing_fields.append("Quantity (must be > 0)")
                    if pkg_unit_weight <= 0:
                        missing_fields.append(f"Unit Weight (must be > 0 {pkg_unit_abbr})")

                    st.error(f"⚠️ **Missing required fields:** {', '.join(missing_fields)}")

    # Display packaging items
    if st.session_state.packaging_list:
        st.markdown("##### Packaging Components List")

        # Create a detailed table view with weights in selected unit
        table_data = []
        pkg_format_str = ".6f" if pkg_unit_abbr == "t" else (".3f" if pkg_unit_abbr == "kg" else ".1f")

        for item in st.session_state.packaging_list:
            # Convert weights from grams to selected unit for display
            unit_weight_display = item['unit_weight'] / pkg_conversion_factor
            total_weight_display = item['total_weight'] / pkg_conversion_factor
            sustainable_weight_display = item['sustainable_weight'] / pkg_conversion_factor

            table_data.append({
                'Code': item['code'],
                'Material': item['material'],
                'Description': item.get('description', ''),
                'Supplier': item.get('supplier', ''),
                'Qty': item['quantity'],
                f'Unit Weight ({pkg_unit_abbr})': f"{unit_weight_display:{pkg_format_str}}",
                f'Total Weight ({pkg_unit_abbr})': f"{total_weight_display:{pkg_format_str}}",
                'Sustainable Type': item['sustainable_type'],
                '% Sustainable': f"{item['sustainable_pct']:.0f}%",
                f'Sustainable Weight ({pkg_unit_abbr})': f"{sustainable_weight_display:{pkg_format_str}}"
            })

        # Display as dataframe
        df_display = pd.DataFrame(table_data)
        st.dataframe(df_display, use_container_width=True)

        # Add delete buttons
        st.markdown("##### Manage Items")
        cols = st.columns(min(len(st.session_state.packaging_list), 5))
        for idx, item in enumerate(st.session_state.packaging_list):
            with cols[idx % len(cols)]:
                if st.button(f"🗑️ {item['code']}", key=f"delete_pkg_{idx}"):
                    st.session_state.packaging_list.pop(idx)
                    st.rerun()

        # Calculate totals
        st.markdown("---")
        total_packaging_weight = sum(item['total_weight'] for item in st.session_state.packaging_list)
        total_sustainable_weight = sum(item['sustainable_weight'] for item in st.session_state.packaging_list)

        if total_packaging_weight > 0:
            sustainable_percentage = (total_sustainable_weight / total_packaging_weight) * 100
        else:
            sustainable_percentage = 0

        # KPI Evaluation
        st.markdown("#### KPI Evaluation")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            # Display total packaging in selected unit
            total_packaging_display = total_packaging_weight / pkg_conversion_factor
            st.metric("Total Packaging", f"{total_packaging_display:{pkg_format_str}} {pkg_unit_abbr}")

        with col2:
            # Display sustainable weight in selected unit
            total_sustainable_display = total_sustainable_weight / pkg_conversion_factor
            st.metric("Sustainable Weight", f"{total_sustainable_display:{pkg_format_str}} {pkg_unit_abbr}")

        with col3:
            color = "🟢" if sustainable_percentage >= packaging_threshold else "🔴"
            st.metric(
                "Overall Sustainable %",
                f"{color} {sustainable_percentage:.1f}%",
                delta=f"{sustainable_percentage - packaging_threshold:.1f}% vs 65% EU requirement"
            )

        with col4:
            if sustainable_percentage >= packaging_threshold:
                st.success("✅ KPI Met (≥65%)")
            else:
                gap = packaging_threshold - sustainable_percentage
                st.error(f"❌ {gap:.1f}% below EU requirement")

        # Store values using field mappings from config
        data[PACKAGING_FIELD_MAPPINGS['total_weight']] = total_packaging_weight / 1000  # Convert to kg
        data[PACKAGING_FIELD_MAPPINGS['sustainable_percentage']] = sustainable_percentage
        data[PACKAGING_FIELD_MAPPINGS['details']] = json.dumps(st.session_state.packaging_list)

        # Progress bar
        st.markdown("#### Progress to EU Taxonomy Target (65%)")
        # Protect against NaN values
        safe_percentage = 0 if (sustainable_percentage is None or math.isnan(sustainable_percentage)) else sustainable_percentage
        safe_threshold = 65 if (packaging_threshold is None or math.isnan(packaging_threshold) or packaging_threshold <= 0) else packaging_threshold
        progress = min(safe_percentage / safe_threshold, 1.0)
        st.progress(progress)

        if sustainable_percentage < packaging_threshold:
            additional_needed = (packaging_threshold * total_packaging_weight / 100) - total_sustainable_weight
            st.info(f"💡 Need {additional_needed:.1f}g more sustainable packaging to meet 65% EU Taxonomy requirement")

    else:
        st.info("No packaging items added yet. Add packaging components above or import from Excel.")
        # Store default values
        data[PACKAGING_FIELD_MAPPINGS['total_weight']] = 0.0
        data[PACKAGING_FIELD_MAPPINGS['sustainable_percentage']] = 0.0

    # Import/Export Packaging - Available always (following same pattern as Parts import)
    st.markdown("#### Import/Export Packaging")
    col1, col2 = st.columns(2)

    with col1:
        # Export only available if packaging exists
        if st.session_state.get('packaging_list'):
            # Create Excel export (more consistent than CSV)
            # Get identifier for file naming
            identifier = st.session_state.get('current_identifier', 'unknown')

            # Prepare data for export (convert to user-friendly format)
            export_data = []
            for item in st.session_state.packaging_list:
                export_data.append({
                    'Code': item.get('code', ''),
                    'Material': item['material'],
                    'Description': item.get('description', ''),
                    'Supplier': item.get('supplier', ''),
                    'Quantity': item['quantity'],
                    'Unit Weight [g]': item['unit_weight'],
                    'Sustainable Type': item['sustainable_type'],
                    'Sustainable %': item['sustainable_pct'],
                    'Total Weight [g]': item['total_weight'],
                    'Sustainable Weight [g]': item['sustainable_weight']
                })

            df_export = pd.DataFrame(export_data)

            # Convert to Excel
            output = BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                df_export.to_excel(writer, sheet_name='Packaging_List', index=False)
            excel_data = output.getvalue()

            st.download_button(
                "📥 Export Packaging List",
                data=excel_data,
                file_name=f"packaging_list_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.caption("💡 Add packaging items to enable export")

    with col2:
        # Import always available
        # Track which file has been processed to prevent infinite rerun loop
        identifier = st.session_state.get('current_identifier', current_identifier)
        processed_files_key = f"processed_import_packaging_{identifier}"
        if processed_files_key not in st.session_state:
            st.session_state[processed_files_key] = set()

        uploaded = st.file_uploader("📤 Import Packaging List", type=['xlsx'], key=f"packaging_uploader_{identifier}")
        if uploaded:
            # Create unique file identifier based on name and size
            file_id = f"{uploaded.name}_{uploaded.size}"

            # Only process if we haven't processed this exact file yet
            if file_id not in st.session_state[processed_files_key]:
                imported_packaging = import_packaging_from_excel(uploaded)
                if imported_packaging:
                    # Check if there are existing packaging items
                    existing_packaging = st.session_state.get('packaging_list', [])

                    if existing_packaging:
                        # Show append/replace choice
                        st.warning(f"⚠️ You have {len(existing_packaging)} existing packaging items. Choose how to handle import:")
                        import_mode = st.radio(
                            "Import mode:",
                            options=["Replace existing items", "Add to existing items"],
                            key=f"import_packaging_mode_{identifier}",
                            help="Replace: Deletes current items and uses only imported items\nAdd: Keeps current items and adds imported items"
                        )

                        col_confirm, col_cancel = st.columns(2)
                        with col_confirm:
                            if st.button("✅ Confirm Import", type="primary", key=f"confirm_import_packaging_{identifier}"):
                                if import_mode == "Replace existing items":
                                    # Replace: overwrite existing packaging
                                    st.session_state.packaging_list = imported_packaging
                                    st.session_state[processed_files_key].add(file_id)
                                    st.success(f"✅ Replaced with {len(imported_packaging)} packaging items from Excel")
                                else:
                                    # Add: append to existing packaging
                                    st.session_state.packaging_list = existing_packaging + imported_packaging
                                    st.session_state[processed_files_key].add(file_id)
                                    st.success(f"✅ Added {len(imported_packaging)} items (Total: {len(existing_packaging) + len(imported_packaging)} items)")
                                st.rerun()
                        with col_cancel:
                            if st.button("❌ Cancel", key=f"cancel_import_packaging_{identifier}"):
                                st.info("Import cancelled")
                                st.rerun()
                    else:
                        # No existing packaging - just import directly
                        st.session_state.packaging_list = imported_packaging
                        st.session_state[processed_files_key].add(file_id)
                        st.success(f"✅ Successfully imported {len(imported_packaging)} packaging items")
                        st.rerun()
            else:
                # File already processed - just show the items
                st.info(f"✅ Imported {len(st.session_state.get('packaging_list', []))} packaging items")

    # Store packaging details
    data[PACKAGING_FIELD_MAPPINGS['details']] = json.dumps(st.session_state.packaging_list)

    return data


# Efficiency Tab (simplified)
def render_efficiency_tab(current_values):
    """Render Efficiency tab with comprehensive evaluation"""
    from config import EFFICIENCY_CRITERIA
    import pandas as pd

    # Check if user is admin for debug messages
    is_admin = is_effective_admin()

    # CRITICAL FIX: Get identifier to scope session state keys per identifier
    # This prevents data from one PL3/GP ID overwriting data for other identifiers
    identifier = get_identifier_from_values(current_values)

    # IMPORTANT: Preserve ALL efficiency fields to prevent data loss when switching pills
    # Check session state first (for current session changes), then fall back to saved values
    # Widget keys from config: product_eff_1, product_eff_2, process_eff_1, etc.
    widget_to_field_mapping = {
        "product_eff_1": "Product_Efficiency_1",
        "product_eff_2": "Product_Efficiency_2",
        "process_eff_1": "Process_Efficiency_1",
        "process_eff_2": "Process_Efficiency_2",
        "process_eff_3": "Process_Efficiency_3",
        "digital_eff_1": "Digital_Efficiency_1"
    }

    # CRITICAL: Copy widget values to persistent storage BEFORE widgets get cleared
    for widget_key, field_name in widget_to_field_mapping.items():
        if widget_key in st.session_state and st.session_state[widget_key] not in ["Not Set", None, ""]:
            persistent_key = f"efficiency_data_{identifier}_{field_name}"
            st.session_state[persistent_key] = st.session_state[widget_key]

    all_efficiency_fields = [
        "Product_Efficiency_1", "Product_Efficiency_2",
        "Process_Efficiency_1", "Process_Efficiency_2", "Process_Efficiency_3",
        "Digital_Efficiency_1"
    ]

    # Initialize data dict from PERSISTENT session state keys (not widget keys which get cleared)
    # Use keys like 'efficiency_data_Product_Efficiency_1' which Streamlit won't clear
    data = {}

    # Load from persistent data keys (these don't get cleared by Streamlit)
    for field_name in all_efficiency_fields:
        persistent_key = f"efficiency_data_{identifier}_{field_name}"

        # Priority 1: Use persistent session state (data stored by us, not cleared by Streamlit)
        if persistent_key in st.session_state and st.session_state[persistent_key] != "Not Set":
            data[field_name] = st.session_state[persistent_key]
            if is_admin:
                st.info(f"🔧 **[ADMIN ONLY]** DEBUG Efficiency: Using persistent data for {field_name} = {st.session_state[persistent_key]}")
        else:
            # Priority 2: Fall back to saved database value
            saved_val = current_values.get(field_name)
            data[field_name] = saved_val
            if is_admin and saved_val:
                st.info(f"🔧 **[ADMIN ONLY]** DEBUG Efficiency: Using saved value for {field_name} = {saved_val}")

    st.markdown("#### Resource Efficiency")

    # Show existing data preview
    efficiency_fields = [
        "Product_Efficiency_1", "Product_Efficiency_2",
        "Process_Efficiency_1", "Process_Efficiency_2", "Process_Efficiency_3",
        "Digital_Efficiency_1"
    ]
    render_data_preview(current_values, efficiency_fields, "Efficiency")

    st.info("""
    **Why this KPI matters:** Highlights ABB's contribution to energy and resource savings in customer operations through efficient and digital solutions.

    **Definition:** Product or solution enables customers to use energy and resources more efficiently.

    **Threshold:** At least one criterion fulfilled.

    **Pass Condition:** Any efficiency category = "Yes."
    """)

    # Track responses for evaluation
    efficiency_results = {}

    # IMPORTANT: Load from PERSISTENT session state first (for current session), then fall back to saved data
    # This ensures status persists across pill changes within the same session
    for category, criteria in EFFICIENCY_CRITERIA.items():
        category_responses = []
        for criterion in criteria:
            # Check persistent storage FIRST (unsaved changes), then database
            persistent_key = f"efficiency_data_{identifier}_{criterion['field']}"
            if persistent_key in st.session_state and st.session_state[persistent_key] not in ["Not Set", None]:
                current_value = st.session_state[persistent_key]
            else:
                current_value = get_string_value(current_values, criterion['field'], 'Not Set')

            category_responses.append(current_value)

        # Category passes if at least one criterion is "Y"
        calculated_result = "Y" in category_responses

        # Load from session state if available, otherwise use calculated value
        session_key = f'efficiency_{identifier}_{category.replace(" ", "_").lower()}_passed'
        efficiency_results[category] = st.session_state.get(session_key, calculated_result)

    # Create pills for each efficiency type
    selected_efficiency_type = st.pills(
        "Select Efficiency Category",
        options=["Product Efficiency", "Process Efficiency", "Digital Efficiency"],
        default="Product Efficiency",
        key="efficiency_type_selector"
    )

    # Product Efficiency
    if selected_efficiency_type == "Product Efficiency":
        st.markdown("##### Product Efficiency")
        st.write("**Definition:** Product efficiency relates to energy-efficient products demonstrating higher efficiency than industry average.")

        product_responses = []
        for criterion in EFFICIENCY_CRITERIA["Product Efficiency"]:
            # Check persistent storage first, then fall back to saved value
            persistent_key = f"efficiency_data_{identifier}_{criterion['field']}"
            current_value = st.session_state.get(persistent_key, get_string_value(current_values, criterion['field'], 'Not Set'))

            response = st.selectbox(
                criterion['question'],
                options=["Not Set", "Y", "N"],
                index=["Not Set", "Y", "N"].index(current_value) if current_value in ["Not Set", "Y", "N"] else 0,
                key=criterion['id']
            )

            # Save to PERSISTENT session state (won't be cleared by Streamlit)
            st.session_state[persistent_key] = response

            if response != "Not Set":
                data[criterion['field']] = response
            product_responses.append(response)

        # Evaluate Product Efficiency
        product_passed = "Y" in product_responses
        efficiency_results["Product Efficiency"] = product_passed
        # Store in session state for persistence across pill changes
        st.session_state[f"efficiency_{identifier}_product_efficiency_passed"] = product_passed

        if product_passed:
            st.success("✅ Product Efficiency criterion MET")
        elif all(r == "N" for r in product_responses):
            st.error("❌ Product Efficiency criterion NOT MET")
        else:
            st.warning("⚠️ Complete all questions to evaluate")

    # Process Efficiency
    elif selected_efficiency_type == "Process Efficiency":
        st.markdown("##### Process Efficiency")
        st.write("**Definition:** Process efficiency relates to services and solutions that contribute to improving process efficiency at customers.")

        process_responses = []
        for criterion in EFFICIENCY_CRITERIA["Process Efficiency"]:
            # Check persistent storage first, then fall back to saved value
            persistent_key = f"efficiency_data_{identifier}_{criterion['field']}"
            current_value = st.session_state.get(persistent_key, get_string_value(current_values, criterion['field'], 'Not Set'))

            response = st.selectbox(
                criterion['question'],
                options=["Not Set", "Y", "N"],
                index=["Not Set", "Y", "N"].index(current_value) if current_value in ["Not Set", "Y", "N"] else 0,
                key=criterion['id']
            )

            # Save to PERSISTENT session state (won't be cleared by Streamlit)
            st.session_state[persistent_key] = response

            if response != "Not Set":
                data[criterion['field']] = response
            process_responses.append(response)

        # Evaluate Process Efficiency
        process_passed = "Y" in process_responses
        efficiency_results["Process Efficiency"] = process_passed
        # Store in session state for persistence across pill changes
        st.session_state[f"efficiency_{identifier}_process_efficiency_passed"] = process_passed

        if process_passed:
            st.success("✅ Process Efficiency criterion MET")
        elif all(r == "N" for r in process_responses):
            st.error("❌ Process Efficiency criterion NOT MET")
        else:
            st.warning("⚠️ Complete all questions to evaluate")

    # Digital Efficiency
    elif selected_efficiency_type == "Digital Efficiency":
        st.markdown("##### Digital Efficiency")
        st.write("**Definition:** Digital efficiency relates to digitally-enabled products for which use optimization services are available.")

        digital_responses = []
        for criterion in EFFICIENCY_CRITERIA["Digital Efficiency"]:
            # Check persistent storage first, then fall back to saved value
            persistent_key = f"efficiency_data_{identifier}_{criterion['field']}"
            current_value = st.session_state.get(persistent_key, get_string_value(current_values, criterion['field'], 'Not Set'))

            response = st.selectbox(
                criterion['question'],
                options=["Not Set", "Y", "N"],
                index=["Not Set", "Y", "N"].index(current_value) if current_value in ["Not Set", "Y", "N"] else 0,
                key=criterion['id']
            )

            # Save to PERSISTENT session state (won't be cleared by Streamlit)
            st.session_state[persistent_key] = response

            if response != "Not Set":
                data[criterion['field']] = response
            digital_responses.append(response)

        # Evaluate Digital Efficiency
        digital_passed = "Y" in digital_responses
        efficiency_results["Digital Efficiency"] = digital_passed
        # Store in session state for persistence across pill changes
        st.session_state[f"efficiency_{identifier}_digital_efficiency_passed"] = digital_passed

        if digital_passed:
            st.success("✅ Digital Efficiency criterion MET")
        elif all(r == "N" for r in digital_responses):
            st.error("❌ Digital Efficiency criterion NOT MET")
        else:
            st.warning("⚠️ Complete all questions to evaluate")

    # Overall KPI Evaluation
    st.markdown("---")
    st.markdown("#### Overall Efficiency KPI Evaluation")

    # Check if any criterion is met
    kpi_met = any(efficiency_results.values())

    # Summary metrics
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        product_status = "✅" if efficiency_results.get("Product Efficiency", False) else "❌"
        st.metric("Product Efficiency", product_status)

    with col2:
        process_status = "✅" if efficiency_results.get("Process Efficiency", False) else "❌"
        st.metric("Process Efficiency", process_status)

    with col3:
        digital_status = "✅" if efficiency_results.get("Digital Efficiency", False) else "❌"
        st.metric("Digital Efficiency", digital_status)

    with col4:
        if kpi_met:
            st.success("🎯 **KPI MET**")
            met_criteria = [k for k, v in efficiency_results.items() if v]
            st.write(f"Passed: {', '.join(met_criteria)}")
        else:
            st.error("❌ **KPI NOT MET**")
            st.write("No criteria fulfilled")

    # Detailed summary
    with st.expander("View Detailed Responses"):
        summary_data = []
        for category, criteria in EFFICIENCY_CRITERIA.items():
            for criterion in criteria:
                value = data.get(criterion['field'], 'Not Set')
                summary_data.append({
                    "Category": category,
                    "Question": criterion['question'][:50] + "...",
                    "Response": value,
                    "Status": "✅" if value == "Y" else "❌" if value == "N" else "⚠️"
                })

        summary_df = pd.DataFrame(summary_data)
        st.dataframe(summary_df, use_container_width=True)

    return data


# Lifetime Tab (comprehensive)
def render_lifetime_tab(current_values):
    """Render comprehensive Lifetime Extension tab with three sub-tabs"""
    from config import LIFETIME_CRITERIA, LIFETIME_EXTENSION_SERVICES

    # IMPORTANT: Preserve ALL lifetime fields to prevent data loss when switching pills
    # Use PERSISTENT session state keys that won't be cleared by Streamlit
    from config import LIFETIME_FIELD_MAPPINGS, LIFETIME_EXTENSION_SERVICE_FIELDS, LIFETIME_CRITERIA

    # CRITICAL: Copy widget values to persistent storage BEFORE widgets get cleared
    # Map widget keys to field names
    widget_to_field_map = {
        "durability_1": "Product_Durability_1",
        "durability_2": "Product_Durability_2",
        "durability_3": "Product_Durability_3",
        "durability_4": "Product_Durability_4",
        "durability_5": "Product_Durability_5",
        "extension_services_main": "Lifetime_ExtensionServices_Offered",
        "extension_8years": LIFETIME_FIELD_MAPPINGS.get('services_8years', 'Lifetime_ExtensionServices_Support8years'),
        "asset_lifetime": LIFETIME_FIELD_MAPPINGS.get('customer_lifetime', 'Lifetime_CustomerAsset_Extended'),
        "asset_8years": LIFETIME_FIELD_MAPPINGS.get('customer_8years', 'Lifetime_CustomerAsset_Support8years')
    }

    # Copy widget values to persistent storage NOW (before they disappear)
    for widget_key, field_name in widget_to_field_map.items():
        if widget_key in st.session_state and st.session_state[widget_key] not in ["Not Set", None, ""] :
            persistent_key = f"lifetime_data_{field_name}"
            st.session_state[persistent_key] = st.session_state[widget_key]

    all_lifetime_fields = [
        "Product_Durability_1", "Product_Durability_2", "Product_Durability_3",
        "Product_Durability_4", "Product_Durability_5",
        "Lifetime_ExtensionServices_Offered", "Lifetime_ExtensionServices_RepairServices",
        "Lifetime_ExtensionServices_PredictiveMaintenance", "Lifetime_ExtensionServices_RemoteMonitoring",
        "Lifetime_ExtensionServices_DigitalUpgrades", "Lifetime_ExtensionServices_SpareParts",
        "Lifetime_ExtensionServices_Support8years",
        "Lifetime_ExtensionCustomer_Lifetime", "Lifetime_ExtensionCustomer_Support8years"
    ]

    # Initialize data dict from PERSISTENT session state keys
    data = {}
    for field_name in all_lifetime_fields:
        persistent_key = f"lifetime_data_{field_name}"

        # Priority 1: Use persistent session state (won't be cleared by Streamlit)
        if persistent_key in st.session_state and st.session_state[persistent_key] not in ["Not Set", None]:
            data[field_name] = st.session_state[persistent_key]
        else:
            # Priority 2: Fall back to saved database value
            data[field_name] = current_values.get(field_name)

    st.markdown("#### Lifetime: Offered with Extended Lifetime")

    st.info("""
    **Why this KPI matters:** Encourages longer-lasting products and services that reduce waste and raw material demand over time.

    **Definition:** Product and services extend asset lifetime ≥ 8 years through durability, upgradeability or support services.

    **Threshold:** At least one category fulfilled + 8-year requirement met.

    **Pass Condition:** ≥ 1 category = "Yes" AND spare parts/software updates available ≥ 8 years.
    """)

    # Show existing data preview
    lifetime_fields = [
        "Product_Durability_1", "Product_Durability_2", "Product_Durability_3",
        "Product_Durability_4", "Product_Durability_5",
        "Lifetime_ExtensionServices_Offered", "Lifetime_ExtensionServices_Support8years",
        "Lifetime_ExtensionCustomer_Lifetime", "Lifetime_ExtensionCustomer_Support8years"
    ]
    render_data_preview(current_values, lifetime_fields, "Lifetime")

    # Track responses for evaluation
    lifetime_results = {}
    mandatory_check = {}

    # IMPORTANT: Load from PERSISTENT session state first (for current session), then fall back to saved data
    # This ensures status persists across pill changes within the same session
    for category, criteria in LIFETIME_CRITERIA.items():
        category_responses = []
        category_mandatory = []

        for criterion in criteria:
            # Check persistent storage FIRST (unsaved changes), then database
            persistent_key = f"lifetime_data_{criterion['field']}"
            if persistent_key in st.session_state and st.session_state[persistent_key] not in ["Not Set", None]:
                current_value = st.session_state[persistent_key]
            else:
                current_value = get_string_value(current_values, criterion['field'], 'Not Set')

            category_responses.append(current_value)
            if criterion.get('mandatory', False):
                category_mandatory.append(current_value)

        # Category passes if at least one criterion is "Y"
        category_passed = "Y" in category_responses

        # Check mandatory requirements (if any)
        mandatory_met = True
        if category_mandatory:
            # "Not applicable" also counts as meeting mandatory requirements
            mandatory_met = all(val in ["Y", "Not applicable"] for val in category_mandatory)

        # Final result: category passes if has at least one Y AND mandatory requirements are met
        final_result = category_passed and mandatory_met

        # Store results
        lifetime_results[category] = final_result
        mandatory_check[category] = mandatory_met

    # Create tabs for each criterion
    # Create pills for lifetime categories
    lifetime_category_options = [
        "Category 1: Product Durability",
        "Category 2: Extension Services",
        "Category 3: Customer Assets"
    ]

    selected_lifetime_category = st.pills(
        "Select Lifetime Category",
        lifetime_category_options,
        selection_mode="single",
        default="Category 1: Product Durability",
        key="lifetime_category_selector"
    )

    # Update session state when category changes
    if selected_lifetime_category:
        st.session_state.active_lifetime_category = selected_lifetime_category

    st.markdown("---")

    # Product Durability & Upgradability
    if selected_lifetime_category == "Category 1: Product Durability":
        st.markdown("##### Category 1: Product Durability & Upgradability")
        st.write("Is the product's lifetime extended beyond its original expected lifetime, thanks to services, maintenance and repairs, modularity, etc.?")
        st.caption("💡 At least one 'Yes' answer is required to fulfill this category")

        durability_responses = []
        durability_mandatory = []

        for criterion in LIFETIME_CRITERIA["Product Durability & Upgradability"]:
            # Check persistent storage first, then fall back to saved value
            persistent_key = f"lifetime_data_{criterion['field']}"
            current_value = st.session_state.get(persistent_key, get_string_value(current_values, criterion['field'], 'Not Set'))

            # Mark mandatory questions
            label = criterion['question']
            if criterion.get('mandatory', False):
                label = f"* {label} (MANDATORY)"

            # For 8-year questions, add "Not applicable" option
            if "8 years" in criterion['question']:
                options = ["Not Set", "Y", "N", "Not applicable"]
                # Handle legacy data
                if current_value not in options:
                    current_value = "Not Set"
            else:
                options = ["Not Set", "Y", "N"]

            response = st.selectbox(
                label,
                options=options,
                index=options.index(current_value) if current_value in options else 0,
                key=criterion['id']
            )

            # Save to PERSISTENT session state
            st.session_state[persistent_key] = response

            if response != "Not Set":
                data[criterion['field']] = response

            durability_responses.append(response)
            if criterion.get('mandatory', False):
                # "Not applicable" counts as meeting the requirement for mandatory fields
                durability_mandatory.append(response in ["Y", "Not applicable"])

        # Evaluate Product Durability
        has_yes = "Y" in durability_responses
        mandatory_met = all(durability_mandatory) if durability_mandatory else True
        durability_passed = has_yes and mandatory_met

        lifetime_results["Product Durability"] = durability_passed
        mandatory_check["Product Durability"] = mandatory_met
        # Store in session state for persistence across pill changes
        st.session_state.lifetime_product_durability_and_upgradability_passed = durability_passed

        st.markdown("---")
        st.markdown("**Category 1 Evaluation:**")
        if durability_passed:
            st.success("✅ **Category 1 FULFILLED** - At least one 'Yes' answer provided and mandatory requirements met")
        elif not mandatory_met:
            st.error("❌ **Category 1 NOT FULFILLED** - Mandatory 8-year requirement NOT MET")
        elif all(r in ["N", "Not applicable"] for r in durability_responses if r != "Not Set"):
            st.error("❌ **Category 1 NOT FULFILLED** - No 'Yes' answers provided")
        else:
            st.warning("⚠️ **Category 1 INCOMPLETE** - Complete all questions to evaluate")

    # Lifetime Extension Services
    elif selected_lifetime_category == "Category 2: Extension Services":
        st.markdown("##### Category 2: Lifetime Extension Services are Offered")
        st.write("Lifetime extension services are offered (preventive maintenance, repair, available spare parts, ...) either as part of contractual agreement or as possible new business opportunity.")
        st.caption("⚠️ **8-year requirement:** The key spare parts for the product must be available for at least 8 years after placing the last unit of the model on the market (EU Taxonomy alignment)")

        # Main question
        persistent_key = "lifetime_data_Lifetime_ExtensionServices_Offered"
        current_value = st.session_state.get(persistent_key, get_string_value(current_values, 'Lifetime_ExtensionServices_Offered', 'Not Set'))

        services_offered = st.selectbox(
            "Are lifetime extension services offered to customers?",
            options=["Not Set", "Y", "N"],
            index=["Not Set", "Y", "N"].index(current_value) if current_value in ["Not Set", "Y", "N"] else 0,
            key="extension_services_main"
        )

        # Save to PERSISTENT session state
        st.session_state[persistent_key] = services_offered

        if services_offered != "Not Set":
            data['Lifetime_ExtensionServices_Offered'] = services_offered

        # If services are offered, show specific services
        if services_offered == "Y":
            st.markdown("**If yes, select the ones that apply:**")
            st.caption("Select all lifetime extension services that are offered to customers")

            # Load existing services from database (JSON format)
            import json
            existing_services_json = get_string_value(current_values, 'Lifetime_ExtensionServices_Details', '')
            try:
                existing_services = json.loads(existing_services_json) if existing_services_json else []
            except (json.JSONDecodeError, TypeError):
                existing_services = []

            # Check session state for unsaved changes
            if 'lifetime_extension_services_list' in st.session_state:
                selected_services_from_session = st.session_state.lifetime_extension_services_list
            else:
                selected_services_from_session = existing_services

            # Create two columns for services checkboxes
            col1, col2 = st.columns(2)

            # Use field mapping from config
            services_selected = []
            for idx, service in enumerate(LIFETIME_EXTENSION_SERVICES):
                col = col1 if idx % 2 == 0 else col2
                with col:
                    # Check if service was previously selected
                    current = service in selected_services_from_session

                    checkbox_value = st.checkbox(service, value=current, key=f"service_{idx}")

                    if checkbox_value:
                        services_selected.append(service)

            # Save selected services as JSON (similar to parts lists)
            if services_selected:
                data['Lifetime_ExtensionServices_Details'] = json.dumps(services_selected)
                st.session_state.lifetime_extension_services_list = services_selected
                st.info(f"Services selected: {', '.join(services_selected)}")
            else:
                # Clear the field if no services selected
                data['Lifetime_ExtensionServices_Details'] = json.dumps([])
                st.session_state.lifetime_extension_services_list = []

        # Mandatory 8-year question with "Not applicable" option
        eight_year_field = LIFETIME_FIELD_MAPPINGS['services_8years']
        persistent_key_8year = f"lifetime_data_{eight_year_field}"
        current_8year = st.session_state.get(persistent_key_8year, get_string_value(current_values, eight_year_field, 'Not Set'))

        st.markdown("---")
        st.markdown("**Mandatory 8-year Spare Parts Requirement:**")
        eight_year_parts = st.selectbox(
            "* Are the key spare parts for the product available for at least 8 years after placing the last unit of the model on the market? (MANDATORY)",
            options=["Not Set", "Y", "N", "Not applicable"],
            index=["Not Set", "Y", "N", "Not applicable"].index(current_8year) if current_8year in ["Not Set", "Y", "N", "Not applicable"] else 0,
            key="extension_8years",
            help="Select 'Not applicable' if this requirement does not apply to your product/solution"
        )

        # Save to PERSISTENT session state
        st.session_state[persistent_key_8year] = eight_year_parts

        if eight_year_parts != "Not Set":
            data[eight_year_field] = eight_year_parts

        # Evaluate Extension Services
        # "Not applicable" counts as meeting the requirement
        services_passed = services_offered == "Y" and eight_year_parts in ["Y", "Not applicable"]
        lifetime_results["Extension Services"] = services_passed
        mandatory_check["Extension Services"] = eight_year_parts in ["Y", "Not applicable", "Not Set"]
        # Store in session state for persistence across pill changes
        st.session_state.lifetime_extension_services_passed = services_passed

        st.markdown("---")
        st.markdown("**Category 2 Evaluation:**")
        if services_passed:
            st.success("✅ **Category 2 FULFILLED** - Services offered and 8-year requirement met")
        elif eight_year_parts == "N":
            st.error("❌ **Category 2 NOT FULFILLED** - Mandatory 8-year spare parts requirement NOT MET")
        elif eight_year_parts == "Not applicable":
            if services_offered == "Y":
                st.info("ℹ️ **Category 2 PARTIAL** - Services offered, but 8-year requirement marked as Not Applicable")
            else:
                st.warning("⚠️ **Category 2 INCOMPLETE** - No services offered")
        elif services_offered == "N":
            st.error("❌ **Category 2 NOT FULFILLED** - No extension services offered")
        else:
            st.warning("⚠️ **Category 2 INCOMPLETE** - Complete all questions to evaluate")

    # Customer Asset Lifetime
    elif selected_lifetime_category == "Category 3: Customer Assets":
        st.markdown("##### Category 3: Lifetime Extension of Customer's Assets")
        st.write("Lifetime extension of customer's assets is made possible thanks to the offering itself and the supporting services (hardware and/or digital).")
        st.caption("⚠️ **8-year requirement:** Hardware components, software support and software/firmware updates must be available for at least 8 years (EU Taxonomy alignment)")

        # Asset lifetime question
        customer_lifetime_field = LIFETIME_FIELD_MAPPINGS['customer_lifetime']
        persistent_key_customer = f"lifetime_data_{customer_lifetime_field}"
        current_asset = st.session_state.get(persistent_key_customer, get_string_value(current_values, customer_lifetime_field, 'Not Set'))

        asset_lifetime = st.selectbox(
            "Does the product/solution contribute to increasing the lifetime of the asset in a sustainable way?",
            options=["Not Set", "Y", "N"],
            index=["Not Set", "Y", "N"].index(current_asset) if current_asset in ["Not Set", "Y", "N"] else 0,
            key="asset_lifetime"
        )

        # Save to PERSISTENT session state
        st.session_state[persistent_key_customer] = asset_lifetime

        if asset_lifetime != "Not Set":
            data[customer_lifetime_field] = asset_lifetime

        # Mandatory 8-year question with "Not applicable" option
        customer_8year_field = LIFETIME_FIELD_MAPPINGS['customer_8years']
        persistent_key_customer_8year = f"lifetime_data_{customer_8year_field}"
        current_asset_8year = st.session_state.get(persistent_key_customer_8year, get_string_value(current_values, customer_8year_field, 'Not Set'))

        st.markdown("---")
        st.markdown("**Mandatory 8-year Support Requirement:**")
        asset_8years = st.selectbox(
            "* Are hardware components, software support and software/firmware, including updates, available to the customer for at least 8 years? (MANDATORY)",
            options=["Not Set", "Y", "N", "Not applicable"],
            index=["Not Set", "Y", "N", "Not applicable"].index(current_asset_8year) if current_asset_8year in ["Not Set", "Y", "N", "Not applicable"] else 0,
            key="asset_8years",
            help="Select 'Not applicable' if this requirement does not apply to your product/solution"
        )

        # Save to PERSISTENT session state
        st.session_state[persistent_key_customer_8year] = asset_8years

        if asset_8years != "Not Set":
            data[customer_8year_field] = asset_8years

        # Evaluate Customer Assets
        # "Not applicable" counts as meeting the requirement
        assets_passed = asset_lifetime == "Y" and asset_8years in ["Y", "Not applicable"]
        lifetime_results["Customer Assets"] = assets_passed
        mandatory_check["Customer Assets"] = asset_8years in ["Y", "Not applicable", "Not Set"]
        # Store in session state for persistence across pill changes
        st.session_state.lifetime_customer_assets_passed = assets_passed

        st.markdown("---")
        st.markdown("**Category 3 Evaluation:**")
        if assets_passed:
            st.success("✅ **Category 3 FULFILLED** - Asset lifetime extension confirmed and 8-year requirement met")
        elif asset_8years == "N":
            st.error("❌ **Category 3 NOT FULFILLED** - Mandatory 8-year support requirement NOT MET")
        elif asset_8years == "Not applicable":
            if asset_lifetime == "Y":
                st.info("ℹ️ **Category 3 PARTIAL** - Asset lifetime extension confirmed, but 8-year requirement marked as Not Applicable")
            else:
                st.warning("⚠️ **Category 3 INCOMPLETE** - No asset lifetime extension")
        elif asset_lifetime == "N":
            st.error("❌ **Category 3 NOT FULFILLED** - Product does not contribute to asset lifetime extension")
        else:
            st.warning("⚠️ **Category 3 INCOMPLETE** - Complete all questions to evaluate")

    # Overall Lifetime KPI Evaluation
    st.markdown("---")
    st.markdown("#### 🎯 Overall Lifetime KPI Evaluation")
    st.caption("**Remember:** Only ONE category needs to be fulfilled for the KPI to pass")

    # Check if any criterion is met
    # Note: Each category result already includes mandatory check, so if ANY category is True, KPI passes
    kpi_met = any(lifetime_results.values())

    # Summary metrics
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        durability_status = "✅" if lifetime_results.get("Product Durability & Upgradability", False) else "❌"
        st.metric("Product Durability", durability_status)

    with col2:
        services_status = "✅" if lifetime_results.get("Lifetime Extension Services", False) else "❌"
        st.metric("Extension Services", services_status)

    with col3:
        assets_status = "✅" if lifetime_results.get("Customer Asset Lifetime", False) else "❌"
        st.metric("Customer Assets", assets_status)

    with col4:
        if kpi_met:
            st.success("🎯 **KPI MET**")
            met_criteria = [k for k, v in lifetime_results.items() if v]
            st.caption(f"✓ {', '.join(met_criteria)}")
        else:
            st.error("❌ **KPI NOT MET**")
            st.caption("No criteria fulfilled")

    # Detailed summary
    with st.expander("View Detailed Responses"):
        summary_data = []

        # Add all responses to summary
        for category, criteria in LIFETIME_CRITERIA.items():
            for criterion in criteria:
                value = data.get(criterion['field'], 'Not Set')
                is_mandatory = criterion.get('mandatory', False)
                summary_data.append({
                    "Category": category,
                    "Question": criterion['question'][:60] + "..." if len(criterion['question']) > 60 else criterion['question'],
                    "Mandatory": "Yes" if is_mandatory else "No",
                    "Response": value,
                    "Status": "✅" if value in ["Y", "Not applicable"] else "❌" if value == "N" else "⚠️"
                })

        if summary_data:
            summary_df = pd.DataFrame(summary_data)
            st.dataframe(summary_df, use_container_width=True)

    return data


# Takeback Tab (simplified)
def render_takeback_tab(current_values):
    """Render Take-back Services tab with comprehensive evaluation"""
    from config import TAKEBACK_SERVICES

    data = {}

    st.markdown("#### Take-back Services")

    # Show existing data preview
    takeback_fields = [
        "Takeback_Recycling", "Takeback_Refurbishment",
        "Takeback_Remanufacturing", "Takeback_Reuse"
    ]
    render_data_preview(current_values, takeback_fields, "Takeback")

    st.info("""
    **Why this KPI matters:** Ensures products are recovered at end-of-life for reuse, refurbishment, or recycling, closing material loops.

    **Definition:** Take-back service offered to customers in key markets (top 60% of sales) for responsible end-of-life management.

    **Threshold:** ≥ 1 take-back option implemented.

    **Pass Condition:** At least one of Recycling / Reuse / Refurbishment / Remanufacturing = "Yes."
    """)

    # Track responses
    takeback_responses = {}

    # Display each takeback service option
    st.markdown("##### Select Take-back Services Offered")

    # Create two columns for better layout
    col1, col2 = st.columns(2)

    services_list = list(TAKEBACK_SERVICES.items())

    # First column (Recycling and Refurbishment)
    with col1:
        for key, service in services_list[:2]:
            with st.expander(f"📦 {service['name']}", expanded=True):
                st.write(f"**Definition:** {service['definition']}")

                # Normalize Y/N to Yes/No for dropdown
                current_value = get_string_value(current_values, service['field'], 'Not Set')
                if current_value == 'Y':
                    current_value = 'Yes'
                elif current_value == 'N':
                    current_value = 'No'

                response = st.selectbox(
                    "Service Offered?",
                    options=["Not Set", "Yes", "No"],
                    index=["Not Set", "Yes", "No"].index(current_value) if current_value in ["Not Set", "Yes", "No"] else 0,
                    key=f"takeback_{key}"
                )

                if response != "Not Set":
                    data[service['field']] = response
                    takeback_responses[service['name']] = response

    # Second column (Remanufacturing and Reuse)
    with col2:
        for key, service in services_list[2:]:
            with st.expander(f"📦 {service['name']}", expanded=True):
                st.write(f"**Definition:** {service['definition']}")

                # Normalize Y/N to Yes/No for dropdown
                current_value = get_string_value(current_values, service['field'], 'Not Set')
                if current_value == 'Y':
                    current_value = 'Yes'
                elif current_value == 'N':
                    current_value = 'No'

                response = st.selectbox(
                    "Service Offered?",
                    options=["Not Set", "Yes", "No"],
                    index=["Not Set", "Yes", "No"].index(current_value) if current_value in ["Not Set", "Yes", "No"] else 0,
                    key=f"takeback_{key}"
                )

                if response != "Not Set":
                    data[service['field']] = response
                    takeback_responses[service['name']] = response

    # KPI Evaluation
    st.markdown("---")
    st.markdown("#### KPI Evaluation")

    # Check if any service is offered
    services_offered = [name for name, response in takeback_responses.items() if response == "Yes"]
    all_answered = len(takeback_responses) == len(TAKEBACK_SERVICES)
    kpi_met = len(services_offered) > 0

    # Display summary
    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("Services Evaluated", f"{len(takeback_responses)}/4")

    with col2:
        st.metric("Services Offered", len(services_offered))

    with col3:
        if kpi_met:
            st.success("🎯 **KPI MET**")
        elif all_answered and not kpi_met:
            st.error("❌ **KPI NOT MET**")
        else:
            st.warning("⚠️ **INCOMPLETE**")

    # Visual summary
    st.markdown("##### Service Status Overview")

    status_cols = st.columns(4)
    for idx, (key, service) in enumerate(TAKEBACK_SERVICES.items()):
        with status_cols[idx]:
            response = takeback_responses.get(service['name'], 'Not Set')
            if response == "Yes":
                st.success(f"✅ {service['name']}")
            elif response == "No":
                st.error(f"❌ {service['name']}")
            else:
                st.warning(f"⚠️ {service['name']}")

    return data


# Recycling Tab (simplified)
def render_recycling_tab(current_values):
    """Render Recycling/End-of-Life Instructions tab with comprehensive evaluation"""
    from config import EOL_INSTRUCTIONS_REQUIREMENTS, CRITICAL_RAW_MATERIALS

    data = {}

    st.markdown("#### Recycling: End-of-Life Instructions")

    # Show existing data preview
    recycling_fields = [
        "Recycling_EoL_Instructions", "Recycling_EoL_Link",
        "Recycling_CriticalRawMaterials", "Recycling_CRM_List"
    ]
    render_data_preview(current_values, recycling_fields, "Recycling")

    st.info("""
    **Why this KPI matters:** Guarantees responsible recycling and safe disposal through transparent end-of-life documentation.

    **Definition:** Public end-of-life instructions available to enable responsible recycling and disposal.

    **Threshold:** Must meet EU WEEE Directive and EU Taxonomy v.4 requirements.

    **Pass Condition:** EoL Instructions link available and complete.
    """)

    # Main question
    # Normalize Y/N to Yes/No for dropdown
    saved_value = get_string_value(current_values, 'Recycling_EoL_Instructions', 'Not Set')
    if saved_value == 'Y':
        saved_value = 'Yes'
    elif saved_value == 'N':
        saved_value = 'No'

    eol_available = st.selectbox(
        "Are End-of-Life instructions available?",
        options=["Not Set", "Yes", "No"],
        index=["Not Set", "Yes", "No"].index(saved_value) if saved_value in ["Not Set", "Yes", "No"] else 0,
        key="eol_instructions_available"
    )

    if eol_available != "Not Set":
        data['Recycling_EoL_Instructions'] = eol_available

    # Show document details if instructions are available
    if eol_available == "Yes":
        st.markdown("##### Document Details")

        col1, col2 = st.columns(2)

        with col1:
            doc_id = st.text_input(
                "Document ID Number",
                value=get_string_value(current_values, 'Recycling_DocID', ''),
                placeholder="e.g., 9AKK108470A4378",
                key="recycling_doc_id",
                help="Enter the official document ID for the End-of-Life instructions"
            )
            if doc_id:
                data['Recycling_DocID'] = doc_id

        with col2:
            doc_link = st.text_input(
                "Document Link (optional)",
                value=get_string_value(current_values, 'Recycling_DocID_Link', ''),
                placeholder="https://...",
                key="recycling_doc_link",
                help="Optional: Provide the URL where the instructions can be accessed"
            )
            if doc_link:
                data['Recycling_DocID_Link'] = doc_link

                # Validate URL format
                if doc_link.startswith(('http://', 'https://')):
                    st.success("✅ Valid URL format")
                else:
                    st.warning("⚠️ URL should start with http:// or https://")

        # Info about what should be included
        with st.expander("ℹ️ What should End-of-Life instructions include?"):
            st.markdown("""
            **Mandatory Requirements (EU WEEE Directive & EU Taxonomy):**
            - Recycling or disposal instructions
            - Mentions of hazardous substances and safe disposal methods
            - Presence and weight of critical raw materials

            **Recommended Add-ons:**
            - Explosion diagram
            - Dismantling instructions
            - Weight of main recyclable materials
            """)

            st.write("**Critical Raw Materials Reference (EU Taxonomy 4, 2023):**")
            crm_cols = st.columns(3)
            for idx, material in enumerate(CRITICAL_RAW_MATERIALS):
                with crm_cols[idx % 3]:
                    st.write(f"• {material}")

        # KPI Evaluation
        st.markdown("---")
        st.markdown("#### KPI Evaluation")

        # Determine KPI status
        # KPI is met if both requirements are satisfied:
        # 1. Instructions available (Yes)
        # 2. Document ID provided
        # Note: Document Link is optional (good to have, but not required for KPI)
        kpi_met = False
        if eol_available == "Yes":
            has_doc_id = bool(data.get('Recycling_DocID', '').strip())
            has_link = bool(data.get('Recycling_DocID_Link', '').strip())

            # Only Doc ID is required for KPI to be met
            kpi_met = has_doc_id

            col1, col2, col3 = st.columns(3)

            with col1:
                if has_doc_id:
                    st.success(f"✅ Doc ID: {data.get('Recycling_DocID', '')}")
                else:
                    st.error("❌ Doc ID Missing")

            with col2:
                if has_link:
                    link = data.get('Recycling_DocID_Link', '')
                    if link.startswith(('http://', 'https://')):
                        st.success("✅ Link Provided (optional)")
                    else:
                        st.warning("⚠️ Link provided but invalid format")
                else:
                    st.info("ℹ️ Link not provided (optional)")

            with col3:
                if kpi_met:
                    st.success("🎯 **KPI MET**")
                else:
                    st.error("❌ **KPI NOT MET**")
                    if not has_doc_id:
                        st.caption("Missing: Doc ID")

        else:
            st.error("❌ **KPI NOT MET** - Instructions not available")

    # Example template
    if st.checkbox("Show example End-of-Life instruction structure"):
        st.markdown("""
        **Example Structure:**
        1. **Product Information**
        - Model number and description
        - Manufacturing date

        2. **Dismantling Instructions**
        - Required tools
        - Step-by-step disassembly

        3. **Material Identification**
        - Material types and locations
        - Marking and labeling

        4. **Hazardous Substances**
        - List of hazardous materials
        - Safe handling procedures
        - Disposal requirements

        5. **Recycling Information**
        - Recyclable components
        - Material separation guidelines
        - Local recycling codes

        6. **Disposal Instructions**
        - Non-recyclable components
        - Proper disposal methods
        - Regulatory compliance notes
        """)

    return data


# EcoSolutions Tab (simplified)
def render_ecosolutions_tab(current_values):
    """Render ABB EcoSolutions tab with comprehensive functionality"""
    from config import ECOSOLUTIONS_INFO

    data = {}

    st.markdown("#### ABB EcoSolutions")

    # Show existing data preview
    ecosolutions_fields = [
        "ABB EcoSolutions", "EcoSolutions_Link", "EcoSolutions_Comment"
    ]
    render_data_preview(current_values, ecosolutions_fields, "EcoSolutions")

    # Info box about EcoSolutions
    st.info(f"""
    **What is ABB EcoSolutions?**

    {ECOSOLUTIONS_INFO['description']}
    """)

    # Main question
    # Normalize Y/N to Yes/No for dropdown
    saved_value = get_string_value(current_values, 'ABB EcoSolutions', 'Not Set')
    if saved_value == 'Y':
        saved_value = 'Yes'
    elif saved_value == 'N':
        saved_value = 'No'

    ecosolutions_wanted = st.selectbox(
        "Would you like to have EcoSolutions for this product?",
        options=["Not Set", "Yes", "No"],
        index=["Not Set", "Yes", "No"].index(saved_value) if saved_value in ["Not Set", "Yes", "No"] else 0,
        key="ecosolutions_wanted"
    )

    if ecosolutions_wanted != "Not Set":
        data['ABB EcoSolutions'] = ecosolutions_wanted

    # Show additional fields based on selection
    if ecosolutions_wanted == "Yes":
        st.markdown("##### EcoSolutions Documentation")

        col1, col2 = st.columns(2)

        with col1:
            eco_doc_id = st.text_input(
                "EcoSolutions Profile Document ID",
                value=get_string_value(current_values, 'Ecosolutions_DocID', ''),
                placeholder="e.g., ABB_IDDD",
                key="ecosolutions_doc_id",
                help="Enter the EcoSolutions profile document identifier"
            )
            if eco_doc_id:
                data['Ecosolutions_DocID'] = eco_doc_id

        # No link field available for EcoSolutions

        # Benefits checklist
        st.markdown("##### EcoSolutions Benefits")
        st.write("Your product will receive:")

        col1, col2 = st.columns(2)
        with col1:
            st.write("✅ EcoSolutions Logo")
            st.write("✅ QR Code for customer access")
            st.write("✅ Transparency certification")
        with col2:
            st.write("✅ Circularity value metrics")
            st.write("✅ Environmental impact data")
            st.write("✅ Customer-facing documentation")

        # Preview section
        with st.expander("🔍 Preview EcoSolutions Components"):
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("""
                **Logo Display:**
                - Product packaging
                - Technical documentation
                - Marketing materials
                - Product labels
                """)
            with col2:
                st.markdown("""
                **QR Code Links To:**
                - Circularity metrics
                - Environmental data
                - Sustainability reports
                - End-of-life instructions
                """)

        # Summary status for EcoSolutions only
        st.markdown("---")
        st.markdown("#### EcoSolutions Status")

        if data.get('Ecosolutions_DocID', ''):
            st.success("✅ EcoSolutions Document ID provided")
        else:
            st.warning("⚠️ EcoSolutions Document ID needed")

    elif ecosolutions_wanted == "No":
        st.info("""
        💡 **Consider EcoSolutions for:**
        - Enhanced product transparency
        - Meeting customer sustainability requirements
        - Competitive differentiation
        - Supporting circular economy goals
        """)

        # Educational content
        with st.expander("ℹ️ Learn More About ABB EcoSolutions"):
            st.markdown("""
            **Key Features:**
            - Customer-facing sustainability tool
            - QR code for instant access
            - Real-time circularity metrics
            - Environmental impact transparency

            **Benefits for Customers:**
            - Easy access to sustainability data
            - Verified environmental claims
            - Support for their own sustainability reporting
            - Transparency in supply chain

            **Benefits for ABB:**
            - Competitive differentiation
            - Demonstrates sustainability leadership
            - Builds customer trust
            - Supports sales with sustainability data
            """)

    else:  # Not Set
        st.info("Please select whether you would like EcoSolutions for this product")

    return data
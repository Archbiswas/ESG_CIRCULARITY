import streamlit as st
import pandas as pd
from io import BytesIO
from SERVICES.logging_service import logger

def create_download_button(data, filename):
    """Create Excel download with comprehensive datetime handling"""
    output = BytesIO()
    
    # Create a copy to avoid modifying original
    data_copy = data.copy()
    
    # Handle all datetime columns
    for col in data_copy.columns:
        if col in data_copy.columns:
            col_data = data_copy[col]
            
            # Check if it's a datetime column
            if hasattr(col_data, 'dt'):
                try:
                    # Try to remove timezone
                    data_copy[col] = col_data.dt.tz_localize(None)
                except AttributeError:
                    # Already timezone-naive
                    pass
                except (TypeError, ValueError) as e:
                    # Convert to string as fallback
                    logger.warning(f"Failed to handle datetime column {col}, converting to string", exception=e)
                    data_copy[col] = col_data.astype(str)
            
            # Also check for individual datetime objects in object columns
            elif data_copy[col].dtype == 'object':
                try:
                    # Try to convert to datetime and remove timezone
                    temp = pd.to_datetime(data_copy[col], errors='coerce')
                    if temp.dt.tz is not None:
                        data_copy[col] = temp.dt.tz_localize(None)
                except (TypeError, ValueError, AttributeError) as e:
                    # Keep as is if conversion fails
                    logger.debug(f"Column {col} could not be converted to datetime, keeping as is", exception=e)
                    pass
    
    # Write to Excel
    try:
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            data_copy.to_excel(writer, index=False)
    except Exception as e:
        # If still fails, convert problematic columns to string
        st.warning(f"Converting datetime columns to text for Excel export")
        for col in data_copy.select_dtypes(include=['datetime64[ns, UTC]', 'datetime64[ns]']).columns:
            data_copy[col] = data_copy[col].astype(str)
        
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            data_copy.to_excel(writer, index=False)
    
    output.seek(0)
    
    st.download_button(
        "📥 Download Excel",
        output.getvalue(),
        filename,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


def overlay_pending_changes(baseline_data: dict, pending_changes: pd.DataFrame) -> dict:
    """
    Overlay pending changes on baseline data, keeping most recent change per field.

    This utility function eliminates code duplication across assessment_tab.py,
    data_input_tab.py, and validation_tab.py where the same logic was repeated.

    Args:
        baseline_data: Dict of current/baseline field values
        pending_changes: DataFrame with columns ['FIELD_UPDATED', 'NEW_VALUE']
                        Should be sorted by CHANGE_TIMESTAMP DESC (newest first)

    Returns:
        Dict with pending changes overlaid on baseline data

    Example:
        >>> baseline = {'KPI1_Design': 0, 'Product_Total_Weight': 10}
        >>> changes = pd.DataFrame({
        ...     'FIELD_UPDATED': ['KPI1_Design', 'KPI1_Design'],
        ...     'NEW_VALUE': [1, 0]  # Most recent is 1
        ... })
        >>> result = overlay_pending_changes(baseline, changes)
        >>> result['KPI1_Design']
        1
    """
    import json

    reconstructed_data = baseline_data.copy()
    processed_fields = set()

    for _, change in pending_changes.iterrows():
        field = change['FIELD_UPDATED']

        # Skip if we've already processed this field (keep only the most recent)
        if field in processed_fields:
            continue

        new_value = change['NEW_VALUE']

        # Parse value if it's a JSON string
        if isinstance(new_value, str) and new_value:
            try:
                parsed_value = json.loads(new_value)
                reconstructed_data[field] = parsed_value
            except (json.JSONDecodeError, ValueError) as e:
                # If not valid JSON, use as-is
                logger.debug(f"Value for {field} is not JSON, using as string: {new_value}")
                reconstructed_data[field] = new_value
        else:
            reconstructed_data[field] = new_value

        processed_fields.add(field)

    logger.debug(f"Overlaid {len(processed_fields)} pending fields on baseline data")
    return reconstructed_data
"""
Tabs package for ABB Circularity Assessment Tool
"""

from .data_input_tab import render_data_input_tab
from .assessment_tab import render_assessment_tab
from .reports_tab import render_reports_tab
from .info_tab import render_info_tab
from .admin_tab import render_admin_tab
from .validation_tab import render_validation_tab

__all__ = [
    'render_data_input_tab',
    'render_assessment_tab',
    'render_reports_tab',
    'render_info_tab',
    'render_admin_tab',
    'render_validation_tab'
]
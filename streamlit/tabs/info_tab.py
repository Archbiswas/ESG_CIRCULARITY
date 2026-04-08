"""
Information Tab Module
Displays help and documentation
"""

import streamlit as st


def render_info_tab():
    """Main info tab renderer"""
    st.header("ℹ️ Information & Help")
    
    # Create sections for different types of information
    render_about_section()
    render_hierarchy_info()
    render_useful_links()
    render_support_section()


def render_about_section():
    """Render about section"""
    st.markdown("""
    ### About This Tool
    
    The ESG Circularity Assessment tool evaluates products against ABB's circularity framework 
    across 8 key categories:
    
    1. **Design** - Recyclability and circular design principles
    2. **Sourcing** - Sustainable material content
    3. **Operations** - Zero waste initiatives
    4. **Packaging & Logistics** - Sustainable packaging
    5. **Efficiency** - Resource and energy efficiency
    6. **Lifetime** - Product durability and serviceability
    7. **Takeback** - End-of-life recovery programs
    8. **Recycling** - Recycling instructions and capabilities
    
    Each category contributes to an overall circularity score that helps track progress 
    toward sustainability goals.
    """)


def render_hierarchy_info():
    """Render hierarchy information"""
    st.markdown("""
    ### Hierarchy Models & Levels

    The tool supports two hierarchy models for circularity assessments:

    #### 📦 Product Line (GPID) Hierarchy
    You can assess at different granularity levels:
    - **Product Group** - Highest level aggregation
    - **Product Line 1-3** - Intermediate levels
    - **GP ID** - Individual product assessment

    #### 🌳 Offering Tree (CID) Hierarchy
    Aligned with ABB's offering structure:
    - **Area** - Top level business area
    - **Business Line (BL)** - Business line within an area
    - **Product Group (PG)** - Product grouping
    - **CID** - Individual Customer Item Designator

    Assessments at higher levels automatically propagate KPI scores to child products
    through inheritance. You can switch between hierarchy models using the sidebar.
    """)


def render_useful_links():
    """Render useful links section"""
    st.markdown("""
    ### Useful Links
    
    - **Circularity at ABB Inside+**: [Circularity Page](https://go.insideplus.abb.com/corporate-functions/sustainability/circularity)
    - **Circularity Wiki**: [KPI Guidelines](https://wiki.inside.abb.com/know-how/abbs-circularity-approach-kpi-guidelines/)
    - **Teams Channel**: [ABB Circularity Reporting](https://teams.microsoft.com/)
    - **SharePoint**: [Sustainability Reporting](https://abb.sharepoint.com/)
    - **Documentation**: [Methodologies & KPIs](https://abb.sharepoint.com/)
    """)


def render_support_section():
    """Render support information"""
    st.markdown("""
    ### Support

    If you encounter any bugs or have suggestions:

    - 📝 **Issue Tracking**: [SharePoint Issue List](https://abb.sharepoint.com/)
    - 📧 **Contact**:
      - fabian.schwab@ch.abb.com
      - rohini.ramachandran@in.abb.com

    Thank you for your feedback and support!
    """)
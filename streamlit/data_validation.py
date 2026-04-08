"""
Enhanced Data Validation for ABB Circularity Assessment Tool
Comprehensive validation for all 8 KPIs and data quality checks
"""

import logging
from typing import Dict, List, Tuple, Any


class EnhancedValidator:
    """Comprehensive data validation for circularity assessments"""

    def __init__(self):
        """Initialize validator with thresholds from config"""
        from config import (
            RECYCLABILITY_RATE_THRESHOLD,
            SUSTAINABLE_MATERIAL_THRESHOLD,
            PACKAGING_SUSTAINABILITY_THRESHOLD
        )
        self.thresholds = {
            'recyclability': RECYCLABILITY_RATE_THRESHOLD,
            'sourcing': SUSTAINABLE_MATERIAL_THRESHOLD,
            'packaging': PACKAGING_SUSTAINABILITY_THRESHOLD
        }
        self.logger = logging.getLogger(__name__)

    def validate_all(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Run all validations and return comprehensive results"""
        all_errors = []
        all_warnings = []

        # Run each KPI validation
        validators = [
            ('KPI1 Design', self.validate_kpi1_design),
            ('KPI2 Sourcing', self.validate_kpi2_sourcing),
            ('KPI3 Waste', self.validate_kpi3_waste),
            ('KPI4 Packaging', self.validate_kpi4_packaging),
            ('KPI5 Efficiency', self.validate_kpi5_efficiency),
            ('KPI6 Lifetime', self.validate_kpi6_lifetime),
            ('KPI7 Takeback', self.validate_kpi7_takeback),
            ('KPI8 Recycling', self.validate_kpi8_recycling),
        ]

        for kpi_name, validator_func in validators:
            try:
                errors, warnings = validator_func(data)
                # Prefix with KPI name for clarity
                all_errors.extend([f"{kpi_name}: {e}" for e in errors])
                all_warnings.extend([f"{kpi_name}: {w}" for w in warnings])
            except Exception as e:
                self.logger.error(f"Error running {kpi_name} validation: {e}")
                all_errors.append(f"{kpi_name}: Validation error - {str(e)}")

        # General validations
        errors, warnings = self._validate_general(data)
        all_errors.extend(errors)
        all_warnings.extend(warnings)

        return {
            'is_valid': len(all_errors) == 0,
            'errors': all_errors,
            'warnings': all_warnings,
            'error_count': len(all_errors),
            'warning_count': len(all_warnings)
        }

    def validate_kpi1_design(self, data: Dict) -> Tuple[List[str], List[str]]:
        """Validate Design KPI (Recyclability Rate)"""
        errors = []
        warnings = []

        recyclability = data.get('Circular Design Principles Recyclability Rate')
        threshold = data.get('Circular Design Principles Recyclability Rate Threshold')
        product_type = data.get('Product_Type')

        # Recyclability rate validation
        if recyclability is not None and recyclability != '':
            try:
                rate = float(recyclability)
                if not 0 <= rate <= 100:
                    errors.append(f"Recyclability rate must be 0-100%, got {rate}%")
                elif rate < threshold if threshold else self.thresholds['recyclability']:
                    warnings.append(f"Recyclability rate {rate}% is below threshold")
            except (ValueError, TypeError):
                errors.append(f"Recyclability rate must be numeric, got: {recyclability}")

        # Threshold validation
        if threshold is not None and threshold != '':
            try:
                thresh = float(threshold)
                if thresh not in [40.0, 80.0]:
                    warnings.append(f"Unusual threshold {thresh}%. Standard: 80% (default) or 40% (EL BA)")
            except (ValueError, TypeError):
                errors.append(f"Threshold must be numeric, got: {threshold}")

        # NEW MAY 2025: Product type validation
        # Accept both Active/Passive (for KPI6 lifetime) and EL/Other BA (for KPI1 recyclability threshold)
        valid_product_types = ['Active', 'Passive', 'EL Product/Solution', 'Other BA Product/Solution', None, '']
        if product_type and product_type not in valid_product_types:
            errors.append(f"KPI1 Design: Product_Type must be 'Active' or 'Passive', got: {product_type}")

        return errors, warnings

    def validate_kpi2_sourcing(self, data: Dict) -> Tuple[List[str], List[str]]:
        """Validate Sourcing KPI (Sustainable Materials)"""
        errors = []
        warnings = []

        total_weight = data.get('Product_Total_Weight')
        material_fields = [
            'Product_Sustainable_Material_Mechanical_Recycled',
            'Product_Sustainable_Material_Chemical_Recycled',
            'Product_Sustainable_Material_Biobased',
            'Product_Sustainable_Material_PostIndustrial',
            'Product_Sustainable_Material_PostConsumer',
            'Product_Sustainable_Material_CertifiedLowEmission'
        ]

        # Total weight validation
        if total_weight is not None and total_weight != '':
            try:
                weight = float(total_weight)
                if weight <= 0:
                    errors.append(f"Product total weight must be positive, got {weight}")
                elif weight > 100000:
                    warnings.append(f"Product weight seems unusually high: {weight} kg")
            except (ValueError, TypeError):
                errors.append(f"Product weight must be numeric, got: {total_weight}")
                return errors, warnings
        else:
            warnings.append("Product total weight not provided - KPI2 cannot be assessed")
            return errors, warnings

        # Sustainable materials validation
        total_sustainable = 0
        weight_val = float(total_weight)

        for field in material_fields:
            mat_value = data.get(field)
            if mat_value is not None and mat_value != '':
                try:
                    mat_weight = float(mat_value)
                    if mat_weight < 0:
                        errors.append(f"{field}: Weight cannot be negative ({mat_weight} kg)")
                    else:
                        total_sustainable += mat_weight
                except (ValueError, TypeError):
                    errors.append(f"{field}: Must be numeric, got {mat_value}")

        # Business logic validation
        if total_sustainable > weight_val:
            errors.append(
                f"Total sustainable materials ({total_sustainable:.2f} kg) "
                f"exceeds product weight ({weight_val:.2f} kg)"
            )

        # Threshold check
        if weight_val > 0:
            percentage = (total_sustainable / weight_val) * 100
            if percentage < self.thresholds['sourcing']:
                warnings.append(
                    f"Sustainable material content {percentage:.1f}% is below "
                    f"{self.thresholds['sourcing']}% threshold (EU Taxonomy requirement)"
                )

        return errors, warnings

    def validate_kpi3_waste(self, data: Dict) -> Tuple[List[str], List[str]]:
        """Validate Waste to Landfill KPI"""
        errors = []
        warnings = []

        waste_method = data.get('Waste_Treatment_Method')
        ul_validation = data.get('UL_2799_Validation')

        if waste_method:
            valid_methods = [
                "No non-hazardous waste is sent to a landfill",
                "Non-hazardous waste is sent to a landfill, where there is no alternative option available within 100km of a facility",
                "Non-hazardous waste is sent to a landfill, where there IS an alternative option available within 100km of a facility"
            ]
            if waste_method not in valid_methods:
                warnings.append(f"Unusual waste treatment method: {waste_method}")

        # If UL validation claimed, check for certificate
        if ul_validation in ['Y', 'Yes', True]:
            cert_number = data.get('UL_Certificate_Number')
            if not cert_number:
                warnings.append("UL 2799 validation claimed but certificate number missing")

        return errors, warnings

    def validate_kpi4_packaging(self, data: Dict) -> Tuple[List[str], List[str]]:
        """Validate Packaging KPI"""
        errors = []
        warnings = []

        total_weight = data.get('Packaging_Total_Weight')
        percentage = data.get('Packaging_Sustainable_Percentage')

        # Weight validation
        if total_weight is not None and total_weight != '':
            try:
                total = float(total_weight)
                if total <= 0:
                    errors.append(f"Packaging total weight must be positive, got {total}")
                elif total > 10000:
                    warnings.append(f"Packaging weight seems unusually high: {total} kg")
            except (ValueError, TypeError):
                errors.append(f"Packaging weight must be numeric, got: {total_weight}")

        # Percentage validation (directly from Excel K58)
        if percentage is not None and percentage != '':
            try:
                pct = float(percentage)
                if pct < 0:
                    errors.append(f"Packaging percentage cannot be negative: {pct}%")
                elif pct > 100:
                    warnings.append(f"Packaging percentage exceeds 100%: {pct}% (this is acceptable if using high-sustainability materials)")
                elif pct < self.thresholds['packaging']:
                    warnings.append(
                        f"Sustainable packaging {pct:.1f}% is below "
                        f"{self.thresholds['packaging']}% threshold"
                    )
            except (ValueError, TypeError):
                errors.append(f"Packaging percentage must be numeric, got: {percentage}")

        return errors, warnings

    def validate_kpi5_efficiency(self, data: Dict) -> Tuple[List[str], List[str]]:
        """Validate Efficiency KPI"""
        errors = []
        warnings = []

        efficiency_fields = [
            'Product_Efficiency_1',
            'Product_Efficiency_2',
            'Process_Efficiency_1',
            'Process_Efficiency_2',
            'Process_Efficiency_3',
            'Digital_Efficiency_1'
        ]

        # Check if at least one efficiency criterion is met
        has_efficiency = any(
            data.get(field) in ['Y', 'Yes', True, 'yes', 'y']
            for field in efficiency_fields
        )

        if not has_efficiency:
            warnings.append(
                "No efficiency criteria marked as 'Yes' - KPI5 will not be met. "
                "Consider adding efficiency improvements."
            )

        return errors, warnings

    def validate_kpi6_lifetime(self, data: Dict) -> Tuple[List[str], List[str]]:
        """Validate Lifetime KPI - NEW MAY 2025 mandatory requirements"""
        errors = []
        warnings = []

        # Check baseline lifetime criteria
        durability_fields = [
            'Product_Durability_1',
            'Product_Durability_3',
            'Product_Durability_4'
        ]
        services_offered = data.get('Lifetime_ExtensionServices_Offered')
        customer_lifetime = data.get('Lifetime_ExtensionCustomer_Lifetime')

        baseline_met = (
            any(data.get(f) in ['Y', 'Yes', True] for f in durability_fields) or
            services_offered in ['Y', 'Yes', True] or
            customer_lifetime in ['Y', 'Yes', True]
        )

        if not baseline_met:
            warnings.append(
                "No baseline lifetime criteria met. Product should offer durability, "
                "services, or customer asset lifetime extension."
            )

        # NEW MAY 2025: Check mandatory 8-year requirements
        product_type = data.get('Product_Type', 'Active')
        durability_2 = data.get('Product_Durability_2')  # 8yr spare parts (legacy field)
        durability_5 = data.get('Product_Durability_5')  # 8yr software (legacy field)
        extension_services_8yr = data.get('Lifetime_ExtensionServices_Support8years')  # New field from UI
        design_lifetime = data.get('Circular Design Principles Lifetime')

        # Check if 8-year requirement is met (check both legacy and new fields)
        eight_year_met = (
            durability_2 in ['Y', 'Yes', True] or
            durability_5 in ['Y', 'Yes', True] or
            extension_services_8yr in ['Y', 'Yes', True, 'Not applicable']
        )

        if product_type == 'Passive':
            # Passive products can use design lifetime OR 8-year requirement
            if design_lifetime not in ['Y', 'Yes', True]:
                if not eight_year_met:
                    errors.append(
                        "KPI6 Lifetime: ⚠️ MANDATORY REQUIREMENT: Active product must provide "
                        "spare parts OR software/firmware support for at least 8 years "
                        "(per ABB Circularity Wiki May 2025 update)"
                    )
        else:  # Active product (or if Product_Type is EL/Other BA, treat as Active)
            # Active products MUST have 8-year commitment
            if not eight_year_met:
                errors.append(
                    "KPI6 Lifetime: ⚠️ MANDATORY REQUIREMENT: Active product must provide "
                    "spare parts OR software/firmware support for at least 8 years "
                    "(per ABB Circularity Wiki May 2025 update)"
                )

        return errors, warnings

    def validate_kpi7_takeback(self, data: Dict) -> Tuple[List[str], List[str]]:
        """Validate Takeback KPI"""
        errors = []
        warnings = []

        takeback_fields = [
            'Takeback_Recycling',
            'Takeback_Refurbishment',
            'Takeback_Remanufacturing',
            'Takeback_Reuse'
        ]

        has_takeback = any(
            data.get(field) in ['Y', 'Yes', True]
            for field in takeback_fields
        )

        if not has_takeback:
            warnings.append(
                "No takeback services offered - consider offering recycling, "
                "refurbishment, remanufacturing, or reuse programs"
            )

        return errors, warnings

    def validate_kpi8_recycling(self, data: Dict) -> Tuple[List[str], List[str]]:
        """Validate Recycling/End-of-Life Instructions KPI"""
        errors = []
        warnings = []

        eol_instructions = data.get('Recycling_EoL_Instructions')
        doc_id = data.get('Recycling_DocID')
        doc_link = data.get('Recycling_DocID_Link')

        if eol_instructions in ['Y', 'Yes', True]:
            # If EoL instructions exist, recommend documentation
            if not doc_id:
                warnings.append("Consider adding document ID for end-of-life instructions")

            if doc_link:
                # Validate URL format
                if not doc_link.startswith(('http://', 'https://')):
                    errors.append("EoL document link must be a valid URL")
        else:
            warnings.append(
                "No end-of-life instructions provided - consider adding recycling/disposal guidance"
            )

        return errors, warnings

    def _validate_general(self, data: Dict) -> Tuple[List[str], List[str]]:
        """General validation checks"""
        errors = []
        warnings = []

        # EPD validation
        if data.get('Environmental Product Declaration - EPD') == 'Yes':
            if not data.get('EPD_Document_ID'):
                warnings.append("EPD: Document ID recommended when EPD is available")
            if not data.get('EPD_Link'):
                warnings.append("EPD: Link recommended when EPD is available")
            elif not data.get('EPD_Link', '').startswith(('http://', 'https://')):
                errors.append("EPD: Link must be a valid URL")

        # LCA validation
        if data.get('Life Cycle Assessment') == 'Yes':
            if not data.get('LCA_Document_ID'):
                warnings.append("LCA: Document ID recommended when LCA is available")
            if not data.get('LCA_Link'):
                warnings.append("LCA: Link recommended when LCA is available")
            elif not data.get('LCA_Link', '').startswith(('http://', 'https://')):
                errors.append("LCA: Link must be a valid URL")

        # Check for empty assessment
        meaningful_keys = [k for k in data.keys() if k not in [
            'assessment_type', 'assessment_identifiers', 'hierarchy_level',
            'HIERARCHY_MODEL', 'IDENTIFIER', 'LAST_MODIFIED'
        ]]
        if not any(data.get(key) for key in meaningful_keys):
            warnings.append("No data entered - assessment will have no KPI scores")

        return errors, warnings


# Legacy class for backward compatibility
class Validator(EnhancedValidator):
    """Backward compatible wrapper for existing code"""

    def validate(self, data):
        """Legacy validation method - delegates to enhanced validator"""
        return self.validate_all(data)
"""
Input Validation Utility

Provides comprehensive validation for user inputs to prevent:
- SQL injection attacks
- Data integrity issues
- Application crashes from malformed data
- Excessive database storage from oversized inputs

Usage:
    from UTILS.input_validation import InputValidator

    # Validate comment
    is_valid, error_msg = InputValidator.validate_comment(user_comment)
    if not is_valid:
        st.error(error_msg)
        return

    # Validate numeric input
    is_valid, error_msg = InputValidator.validate_numeric(value, min_val=0, max_val=1000000)

    # Validate text field
    is_valid, error_msg = InputValidator.validate_text(text, max_length=500)

    # Sanitize all fields in a dictionary
    clean_data, errors, auto_fixes = InputValidator.sanitize_dict(user_data)
"""

import re
import math
from typing import Any, Dict, List, Optional, Tuple


def _get_logger():
    """Lazy import logger to avoid circular import"""
    from SERVICES.logging_service import logger
    return logger


class InputValidator:
    """Centralized input validation for all user-provided data"""

    # Field length limits (aligned with database schema)
    MAX_COMMENT_LENGTH = 5000
    MAX_TEXT_FIELD_LENGTH = 1000
    MAX_IDENTIFIER_LENGTH = 255
    MAX_CATEGORY_LENGTH = 100

    # Numeric range limits
    MIN_WEIGHT = 0
    MAX_WEIGHT = 1_000_000_000  # 1 billion kg (sanity check)
    MIN_PERCENTAGE = 0
    MAX_PERCENTAGE = 100
    MIN_YEAR = 2000
    MAX_YEAR = 2100

    # SQL injection patterns (blacklist approach for dangerous keywords)
    SQL_INJECTION_PATTERNS = [
        r'(\b(DROP|DELETE|TRUNCATE|ALTER|CREATE|EXEC|EXECUTE|UNION|INSERT|UPDATE)\b)',  # DDL/DML
        r'(--|\;|\/\*|\*\/)',  # SQL comments and statement terminators
        r'(\bOR\b.*=.*|\bAND\b.*=.*)',  # Boolean-based injection
        r'(\'.*\bOR\b.*\'|\".*\bOR\b.*\")',  # String-based injection
        r'(\bXP_|\bSP_)',  # SQL Server procedures
    ]

    # Special character restrictions
    ALLOWED_TEXT_CHARS = r'^[a-zA-Z0-9\s\.\,\-\_\(\)\[\]\:\;\!\?\@\#\$\%\&\*\+\=\/\\\'\"]*$'
    ALLOWED_COMMENT_CHARS = r'^[a-zA-Z0-9\s\.\,\-\_\(\)\[\]\:\;\!\?\@\#\$\%\&\*\+\=\/\\\'\"\n\r\t]*$'

    @classmethod
    def validate_comment(cls, comment: Optional[str], field_name: str = "Comment") -> Tuple[bool, Optional[str]]:
        """
        Validate user comment field

        Args:
            comment: User-provided comment text
            field_name: Name of the field (for error messages)

        Returns:
            (is_valid, error_message)
        """
        # Allow empty comments
        if not comment or comment.strip() == "":
            return True, None

        # Check length
        if len(comment) > cls.MAX_COMMENT_LENGTH:
            error_msg = f"{field_name} exceeds maximum length of {cls.MAX_COMMENT_LENGTH} characters (current: {len(comment)})"
            _get_logger().warning(f"Comment validation failed: {error_msg}")
            return False, error_msg

        # Check for SQL injection patterns
        for pattern in cls.SQL_INJECTION_PATTERNS:
            if re.search(pattern, comment, re.IGNORECASE):
                error_msg = f"{field_name} contains disallowed SQL keywords or characters"
                _get_logger().warning(f"SQL injection attempt detected in comment", field=field_name, pattern=pattern)
                return False, error_msg

        # Check for allowed characters (allows newlines and common punctuation)
        if not re.match(cls.ALLOWED_COMMENT_CHARS, comment):
            error_msg = f"{field_name} contains invalid special characters"
            _get_logger().warning(f"Invalid characters in comment", field=field_name)
            return False, error_msg

        return True, None

    @classmethod
    def validate_text(cls, text: Optional[str], field_name: str = "Text",
                     max_length: Optional[int] = None) -> Tuple[bool, Optional[str]]:
        """
        Validate general text field

        Args:
            text: User-provided text
            field_name: Name of the field (for error messages)
            max_length: Override default max length

        Returns:
            (is_valid, error_message)
        """
        # Allow empty text
        if not text or text.strip() == "":
            return True, None

        # Check length
        max_len = max_length or cls.MAX_TEXT_FIELD_LENGTH
        if len(text) > max_len:
            error_msg = f"{field_name} exceeds maximum length of {max_len} characters (current: {len(text)})"
            _get_logger().warning(f"Text validation failed: {error_msg}")
            return False, error_msg

        # Check for SQL injection patterns
        for pattern in cls.SQL_INJECTION_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                error_msg = f"{field_name} contains disallowed SQL keywords or characters"
                _get_logger().warning(f"SQL injection attempt detected in text field", field=field_name)
                return False, error_msg

        # Check for allowed characters (no newlines for regular text fields)
        if not re.match(cls.ALLOWED_TEXT_CHARS, text):
            error_msg = f"{field_name} contains invalid special characters"
            _get_logger().warning(f"Invalid characters in text field", field=field_name)
            return False, error_msg

        return True, None

    @classmethod
    def validate_numeric(cls, value: Any, field_name: str = "Value",
                        min_val: Optional[float] = None,
                        max_val: Optional[float] = None,
                        allow_negative: bool = False,
                        allow_zero: bool = True) -> Tuple[bool, Optional[str]]:
        """
        Validate numeric field

        Args:
            value: Numeric value to validate
            field_name: Name of the field (for error messages)
            min_val: Minimum allowed value
            max_val: Maximum allowed value
            allow_negative: Whether to allow negative values
            allow_zero: Whether to allow zero

        Returns:
            (is_valid, error_message)
        """
        # Allow None/empty
        if value is None or value == "":
            return True, None

        # Convert to float if needed
        try:
            if isinstance(value, str):
                # Extract numeric value using regex (handles "100 kg", "85%", etc.)
                numbers = re.findall(r'-?\d+\.?\d*', value)
                if not numbers:
                    return True, None  # Empty string after extraction
                numeric_value = float(numbers[0])
            else:
                numeric_value = float(value)
        except (ValueError, TypeError) as e:
            error_msg = f"{field_name} is not a valid number: {value}"
            _get_logger().warning(f"Numeric validation failed", field=field_name, value=value, exception=e)
            return False, error_msg

        # Check for NaN - treat as empty/None (allow it)
        if math.isnan(numeric_value):
            _get_logger().debug(f"NaN value treated as empty", field=field_name)
            return True, None

        # Check for Inf
        if math.isinf(numeric_value):
            error_msg = f"{field_name} is not a finite number: {numeric_value}"
            _get_logger().warning(f"Infinite value not allowed", field=field_name, value=numeric_value)
            return False, error_msg

        # Check negative values
        try:
            if not allow_negative and numeric_value < 0:
                error_msg = f"{field_name} cannot be negative: {numeric_value}"
                _get_logger().warning(f"Negative value not allowed", field=field_name, value=numeric_value)
                return False, error_msg
        except TypeError as e:
            error_msg = f"{field_name} has invalid type for comparison (expected numeric, got {type(numeric_value).__name__}): {numeric_value}"
            _get_logger().error(f"Type error in negative check", field=field_name, value=numeric_value, value_type=type(numeric_value).__name__, error=str(e))
            return False, error_msg

        # Check zero
        try:
            if not allow_zero and numeric_value == 0:
                error_msg = f"{field_name} cannot be zero"
                _get_logger().warning(f"Zero value not allowed", field=field_name)
                return False, error_msg
        except TypeError as e:
            error_msg = f"{field_name} has invalid type for comparison (expected numeric, got {type(numeric_value).__name__}): {numeric_value}"
            _get_logger().error(f"Type error in zero check", field=field_name, value=numeric_value, value_type=type(numeric_value).__name__, error=str(e))
            return False, error_msg

        # Check min/max ranges
        try:
            if min_val is not None and numeric_value < min_val:
                error_msg = f"{field_name} is below minimum allowed value of {min_val}: {numeric_value}"
                _get_logger().warning(f"Value below minimum", field=field_name, value=numeric_value, min=min_val)
                return False, error_msg
        except TypeError as e:
            error_msg = f"{field_name} has invalid type for min comparison (expected numeric, got {type(numeric_value).__name__}): {numeric_value}"
            _get_logger().error(f"Type error in min check", field=field_name, value=numeric_value, value_type=type(numeric_value).__name__, min_val=min_val, error=str(e))
            return False, error_msg

        try:
            if max_val is not None and numeric_value > max_val:
                error_msg = f"{field_name} exceeds maximum allowed value of {max_val}: {numeric_value}"
                _get_logger().warning(f"Value exceeds maximum", field=field_name, value=numeric_value, max=max_val)
                return False, error_msg
        except TypeError as e:
            error_msg = f"{field_name} has invalid type for max comparison (expected numeric, got {type(numeric_value).__name__}): {numeric_value}"
            _get_logger().error(f"Type error in max check", field=field_name, value=numeric_value, value_type=type(numeric_value).__name__, max_val=max_val, error=str(e))
            return False, error_msg

        return True, None

    @classmethod
    def validate_weight(cls, weight: Any, field_name: str = "Weight") -> Tuple[bool, Optional[str]]:
        """Validate weight field (specialized numeric validation)"""
        return cls.validate_numeric(
            weight,
            field_name=field_name,
            min_val=cls.MIN_WEIGHT,
            max_val=cls.MAX_WEIGHT,
            allow_negative=False,
            allow_zero=True
        )

    @classmethod
    def validate_percentage(cls, percentage: Any, field_name: str = "Percentage") -> Tuple[bool, Optional[str]]:
        """Validate percentage field (0-100)"""
        return cls.validate_numeric(
            percentage,
            field_name=field_name,
            min_val=cls.MIN_PERCENTAGE,
            max_val=cls.MAX_PERCENTAGE,
            allow_negative=False,
            allow_zero=True
        )

    @classmethod
    def validate_year(cls, year: Any, field_name: str = "Year") -> Tuple[bool, Optional[str]]:
        """Validate year field (2000-2100)"""
        return cls.validate_numeric(
            year,
            field_name=field_name,
            min_val=cls.MIN_YEAR,
            max_val=cls.MAX_YEAR,
            allow_negative=False,
            allow_zero=False
        )

    @classmethod
    def sanitize_dict(cls, data: Dict[str, Any],
                     comment_fields: Optional[List[str]] = None,
                     text_fields: Optional[List[str]] = None,
                     numeric_fields: Optional[List[str]] = None,
                     skip_validation_fields: Optional[List[str]] = None,
                     url_fields: Optional[List[str]] = None) -> Tuple[Dict[str, Any], List[str], List[str]]:
        """
        Sanitize and validate all fields in a dictionary

        Args:
            data: Dictionary of field values to validate
            comment_fields: List of field names that are comments (optional)
            text_fields: List of field names that are text (optional)
            numeric_fields: List of field names that are numeric (optional)
            skip_validation_fields: List of field names to skip validation (e.g., JSON data) (optional)
            url_fields: List of field names that are URLs (optional, auto-detected if ends with _Link)

        Returns:
            (sanitized_data, validation_errors, auto_fixes)
            - auto_fixes: List of fields that were auto-corrected (e.g., URLs with missing protocol)
        """
        sanitized = {}
        errors = []
        auto_fixes = []

        # Default field type detection
        if comment_fields is None:
            comment_fields = ['User_Comment', 'COMMENT', 'Comment', 'Notes', 'Description']
        if text_fields is None:
            text_fields = []
        if numeric_fields is None:
            numeric_fields = []
        if skip_validation_fields is None:
            skip_validation_fields = []
        if url_fields is None:
            url_fields = []

        for key, value in data.items():
            # Skip None values
            if value is None:
                sanitized[key] = None
                continue

            # Skip validation for JSON fields (structured data that may contain special chars)
            if key in skip_validation_fields:
                sanitized[key] = value
                continue

            # Validate URLs (auto-detect fields ending with _Link or explicitly listed)
            if key in url_fields or key.endswith('_Link'):
                is_valid, error_msg, corrected_url = cls.validate_url(value, field_name=key)
                if not is_valid:
                    errors.append(f"{key}: {error_msg}")
                    continue
                # Use corrected URL if auto-fixed, otherwise use original (stripped)
                if corrected_url:
                    sanitized[key] = corrected_url
                    auto_fixes.append(f"{key}: Added 'https://' prefix")
                else:
                    sanitized[key] = value.strip() if isinstance(value, str) else value

            # Validate comments
            elif key in comment_fields:
                is_valid, error_msg = cls.validate_comment(value, field_name=key)
                if not is_valid:
                    errors.append(f"{key}: {error_msg}")
                    continue
                sanitized[key] = value

            # Validate text fields
            elif key in text_fields or isinstance(value, str):
                is_valid, error_msg = cls.validate_text(value, field_name=key)
                if not is_valid:
                    errors.append(f"{key}: {error_msg}")
                    continue
                sanitized[key] = value.strip() if isinstance(value, str) else value

            # Validate numeric fields
            elif key in numeric_fields or isinstance(value, (int, float)):
                is_valid, error_msg = cls.validate_numeric(value, field_name=key)
                if not is_valid:
                    errors.append(f"{key}: {error_msg}")
                    continue
                sanitized[key] = value

            # Pass through other types
            else:
                sanitized[key] = value

        if errors:
            _get_logger().warning(f"Data validation found {len(errors)} errors", errors=errors)

        if auto_fixes:
            _get_logger().info(f"Data validation auto-fixed {len(auto_fixes)} fields", auto_fixes=auto_fixes)

        return sanitized, errors, auto_fixes

    @classmethod
    def validate_identifier(cls, identifier: Optional[str], field_name: str = "Identifier") -> Tuple[bool, Optional[str]]:
        """
        Validate identifier field (GPID, Division, etc.)

        Args:
            identifier: Identifier value
            field_name: Name of the field (for error messages)

        Returns:
            (is_valid, error_message)
        """
        if not identifier or identifier.strip() == "":
            error_msg = f"{field_name} cannot be empty"
            return False, error_msg

        # Check length
        if len(identifier) > cls.MAX_IDENTIFIER_LENGTH:
            error_msg = f"{field_name} exceeds maximum length of {cls.MAX_IDENTIFIER_LENGTH} characters"
            return False, error_msg

        # Check for SQL injection
        for pattern in cls.SQL_INJECTION_PATTERNS:
            if re.search(pattern, identifier, re.IGNORECASE):
                error_msg = f"{field_name} contains disallowed characters"
                _get_logger().warning(f"SQL injection attempt in identifier", field=field_name)
                return False, error_msg

        return True, None

    @classmethod
    def validate_url(cls, url: Optional[str], field_name: str = "URL") -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Validate URL field (EPD_Link, Documentation_Links, etc.)

        URLs are stored as strings and not executed as SQL, so SQL injection checks
        are not needed. We only validate format and length.

        Auto-fixes URLs missing http/https prefix by prepending https://

        Args:
            url: URL value
            field_name: Name of the field (for error messages)

        Returns:
            (is_valid, error_message, corrected_url)
            - corrected_url is returned if URL was auto-fixed, None otherwise
        """
        # Allow empty URLs
        if not url or url.strip() == "":
            return True, None, None

        url = url.strip()
        was_auto_fixed = False

        # Check length (URLs can be quite long due to query parameters and encoded chars)
        MAX_URL_LENGTH = 2000  # Standard browser URL length limit
        if len(url) > MAX_URL_LENGTH:
            error_msg = f"{field_name} exceeds maximum length of {MAX_URL_LENGTH} characters (current: {len(url)})"
            _get_logger().warning(f"URL validation failed: {error_msg}")
            return False, error_msg, None

        # Basic URL format check (http://, https://, ftp://)
        url_lower = url.lower()
        if not (url_lower.startswith('http://') or url_lower.startswith('https://') or url_lower.startswith('ftp://')):
            # Auto-fix: prepend https://
            corrected_url = f"https://{url}"
            _get_logger().info(f"Auto-fixed URL missing protocol", field=field_name, original=url[:100], corrected=corrected_url[:100])
            url = corrected_url
            was_auto_fixed = True

        # Check for obviously malicious patterns (script injection in URLs)
        dangerous_patterns = [
            r'<script',
            r'javascript:',
            r'onerror=',
            r'onload=',
        ]
        for pattern in dangerous_patterns:
            if re.search(pattern, url, re.IGNORECASE):
                error_msg = f"{field_name} contains potentially malicious content"
                _get_logger().warning(f"Malicious pattern detected in URL", field=field_name)
                return False, error_msg, None

        # Return corrected URL if it was auto-fixed
        return True, None, url if was_auto_fixed else None

    @classmethod
    def detect_excel_errors(cls, data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Detect Excel formula errors in data dictionary

        Excel formula errors include:
        - #VALUE! - Wrong type of argument or operand
        - #DIV/0! - Division by zero
        - #REF! - Invalid cell reference
        - #N/A - Value not available
        - #NUM! - Invalid numeric value
        - #NAME? - Unrecognized formula name
        - #NULL! - Incorrect range operator

        Args:
            data: Dictionary of field names to values

        Returns:
            Tuple of (has_errors: bool, error_list: List[str])
            error_list contains strings like "field_name: #VALUE!"
        """
        excel_error_patterns = [
            '#VALUE!',
            '#DIV/0!',
            '#REF!',
            '#N/A',
            '#NUM!',
            '#NAME?',
            '#NULL!'
        ]

        errors_found = []

        for field_name, value in data.items():
            if value is None:
                continue

            # Convert to string for checking
            value_str = str(value).strip().upper()

            # Check if value matches any Excel error pattern
            for error_pattern in excel_error_patterns:
                if value_str == error_pattern.upper():
                    errors_found.append(f"{field_name}: {error_pattern}")
                    _get_logger().warning(f"Excel error detected", field=field_name, error=error_pattern)
                    break

        has_errors = len(errors_found) > 0
        return has_errors, errors_found
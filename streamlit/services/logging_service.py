"""
Centralized Logging Service for ABB Circularity Assessment Tool
Provides structured logging with file persistence and user context
"""

import logging
import os
from datetime import datetime
from typing import Optional, Dict, Any
import streamlit as st
from logging.handlers import RotatingFileHandler


class AppLogger:
    """Centralized logging for ABB Circularity Tool"""

    _instance = None
    _logger = None

    def __new__(cls):
        """Singleton pattern - only one logger instance"""
        if cls._instance is None:
            cls._instance = super(AppLogger, cls).__new__(cls)
            cls._instance._initialize_logger()
        return cls._instance

    def _initialize_logger(self):
        """Initialize the logger with file and console handlers"""
        if self._logger is not None:
            return  # Already initialized

        # Create logger
        self._logger = logging.getLogger('ABB_Circularity')
        self._logger.setLevel(logging.INFO)

        # Prevent duplicate handlers
        if self._logger.handlers:
            return

        # Create logs directory if it doesn't exist
        log_dir = os.path.join(os.getcwd(), 'logs')
        os.makedirs(log_dir, exist_ok=True)

        # File handler with rotation (max 10MB, keep 5 backups)
        log_file = os.path.join(log_dir, 'circularity_app.log')
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5
        )
        file_handler.setLevel(logging.INFO)

        # Console handler (for development)
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.WARNING)  # Only warnings/errors to console

        # Detailed formatter
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(filename)s:%(lineno)d | %(funcName)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)

        # Add handlers
        self._logger.addHandler(file_handler)
        self._logger.addHandler(console_handler)

        # Log initialization
        self._logger.info("="*80)
        self._logger.info("ABB Circularity Assessment Tool - Logging Initialized")
        self._logger.info("="*80)

    def _get_user_context(self) -> str:
        """Get current user from session state"""
        return st.session_state.get('username', 'Unknown')

    def _get_identifier_context(self) -> str:
        """Get current identifier from session state"""
        return st.session_state.get('current_identifier', 'None')

    def _format_message(self, message: str, user: Optional[str] = None,
                       identifier: Optional[str] = None, **kwargs) -> str:
        """Format message with context"""
        user = user or self._get_user_context()
        identifier = identifier or self._get_identifier_context()

        msg_parts = [f"USER={user}", f"ID={identifier}", message]

        # Add any additional context
        if kwargs:
            for key, value in kwargs.items():
                msg_parts.append(f"{key}={value}")

        return " | ".join(msg_parts)

    # Public logging methods

    def info(self, message: str, **kwargs):
        """Log informational message"""
        formatted = self._format_message(message, **kwargs)
        self._logger.info(formatted)

    def warning(self, message: str, **kwargs):
        """Log warning message"""
        formatted = self._format_message(message, **kwargs)
        self._logger.warning(formatted)

    def error(self, message: str, exception: Optional[Exception] = None, **kwargs):
        """Log error message"""
        formatted = self._format_message(message, **kwargs)
        if exception:
            formatted += f" | EXCEPTION={str(exception)}"
        self._logger.error(formatted)

    def debug(self, message: str, **kwargs):
        """Log debug message"""
        formatted = self._format_message(message, **kwargs)
        self._logger.debug(formatted)

    def critical(self, message: str, exception: Optional[Exception] = None, **kwargs):
        """Log critical error"""
        formatted = self._format_message(message, **kwargs)
        if exception:
            formatted += f" | EXCEPTION={str(exception)}"
        self._logger.critical(formatted)

    # Specialized logging methods

    def log_user_action(self, action: str, details: Optional[str] = None, **kwargs):
        """Log user actions"""
        message = f"ACTION={action}"
        if details:
            message += f" | DETAILS={details}"
        self.info(message, **kwargs)

    def log_data_change(self, change_type: str, identifier: str,
                       fields_changed: list, **kwargs):
        """Log data modifications"""
        message = f"DATA_CHANGE={change_type} | FIELDS={','.join(fields_changed)}"
        self.info(message, identifier=identifier, **kwargs)

    def log_database_operation(self, operation: str, table: str,
                              identifier: str, success: bool = True, **kwargs):
        """Log database operations"""
        status = "SUCCESS" if success else "FAILED"
        message = f"DB_OP={operation} | TABLE={table} | STATUS={status}"
        if success:
            self.info(message, identifier=identifier, **kwargs)
        else:
            self.error(message, identifier=identifier, **kwargs)

    def log_validation_failure(self, errors: list, warnings: list, **kwargs):
        """Log validation failures"""
        message = f"VALIDATION_FAILED | ERRORS={len(errors)} | WARNINGS={len(warnings)}"
        self.warning(message, **kwargs)

        # Log each error
        for error in errors:
            self.warning(f"VALIDATION_ERROR | {error}", **kwargs)

    def log_excel_upload(self, filename: str, identifier: str,
                        success: bool = True, **kwargs):
        """Log Excel upload operations"""
        status = "SUCCESS" if success else "FAILED"
        message = f"EXCEL_UPLOAD={filename} | STATUS={status}"
        if success:
            self.info(message, identifier=identifier, **kwargs)
        else:
            self.error(message, identifier=identifier, **kwargs)

    def log_assessment_calculation(self, identifier: str, score: float,
                                   kpis_fulfilled: int, **kwargs):
        """Log assessment calculations"""
        message = f"ASSESSMENT_CALC | SCORE={score:.1f}% | KPIS={kpis_fulfilled}/8"
        self.info(message, identifier=identifier, **kwargs)

    def log_validation_workflow(self, action: str, change_ids: list,
                               validator: str, **kwargs):
        """Log 4-eye validation actions"""
        message = f"VALIDATION_WORKFLOW={action} | CHANGES={len(change_ids)} | VALIDATOR={validator}"
        self.info(message, **kwargs)

    def log_cache_operation(self, operation: str, cache_key: Optional[str] = None, **kwargs):
        """Log cache operations"""
        message = f"CACHE={operation}"
        if cache_key:
            message += f" | KEY={cache_key}"
        self.debug(message, **kwargs)

    def log_session_event(self, event: str, **kwargs):
        """Log session lifecycle events"""
        message = f"SESSION={event}"
        self.info(message, **kwargs)

    def log_performance(self, operation: str, duration_ms: float, **kwargs):
        """Log performance metrics"""
        message = f"PERFORMANCE={operation} | DURATION={duration_ms:.2f}ms"
        self.info(message, **kwargs)


# Global logger instance
logger = AppLogger()


# Convenience functions for easy import
def log_info(message: str, **kwargs):
    """Shorthand for logger.info()"""
    logger.info(message, **kwargs)


def log_warning(message: str, **kwargs):
    """Shorthand for logger.warning()"""
    logger.warning(message, **kwargs)


def log_error(message: str, exception: Optional[Exception] = None, **kwargs):
    """Shorthand for logger.error()"""
    logger.error(message, exception=exception, **kwargs)


def log_user_action(action: str, details: Optional[str] = None, **kwargs):
    """Shorthand for logger.log_user_action()"""
    logger.log_user_action(action, details=details, **kwargs)


def log_data_change(change_type: str, identifier: str, fields_changed: list, **kwargs):
    """Shorthand for logger.log_data_change()"""
    logger.log_data_change(change_type, identifier, fields_changed, **kwargs)


# Context manager for timing operations
class LogPerformance:
    """Context manager for logging operation performance"""

    def __init__(self, operation: str, **kwargs):
        self.operation = operation
        self.kwargs = kwargs
        self.start_time = None

    def __enter__(self):
        import time
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        import time
        duration_ms = (time.time() - self.start_time) * 1000
        logger.log_performance(self.operation, duration_ms, **self.kwargs)
        return False  # Don't suppress exceptions


# Example usage:
"""
from SERVICES.logging_service import logger, log_user_action, LogPerformance

# Simple logging
logger.info("User logged in")
log_user_action("LOGIN", "Successful authentication")

# With context
logger.log_data_change("UPDATE", "31069", ["KPI1_Design", "KPI2_Sourcing"])

# Error logging
try:
    risky_operation()
except Exception as e:
    logger.error("Operation failed", exception=e, operation="risky_operation")

# Performance logging
with LogPerformance("excel_upload", filename="assessment.xlsx"):
    process_excel_file()
"""
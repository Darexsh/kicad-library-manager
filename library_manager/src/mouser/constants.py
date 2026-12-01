"""Shared Mouser API and BOM constants."""

BASE_URL = "https://api.mouser.com/api/v1.0"

# ===========================
# ICONS
# ===========================
ICON_OK = "✔"
ICON_FAIL = "✘"
ICON_INFO = "ℹ"
ICON_WARN = "⚠"
ICON_LOAD = "⟳"
ICON_BOX = "📦"

# ===========================
# USER VARIABLES
# ===========================
# Environment variable name for Mouser API key
ENVIRONMENT_VARIABLE_API_KEY_NAME = "MOUSER_API_KEY"

# CSV column names used in BOM files
CSV_MOUSER_COLUMN_NAME = "MNR"
CSV_QUANTITY_COLUMN_NAME = "Qty"
CSV_REFERENCE_COLUMN_NAME = "Reference"
CSV_DELIMITER = ","

# API retry settings
API_TIMEOUT_MAX_RETRIES = 10
API_TIMEOUT_SLEEP_S = 2

# Maximum length for displaying summarized Reference values
MAX_REFERENCE_DISPLAY_LENGTH = 21


# ===========================
# API REQUEST BASE CLASS
# ===========================

__all__ = [name for name in globals() if not name.startswith("__")]

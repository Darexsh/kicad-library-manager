"""Mouser API requests and cart operations."""

import json
import os

import requests

from .constants import (
    BASE_URL,
    ENVIRONMENT_VARIABLE_API_KEY_NAME,
    ICON_BOX,
    ICON_FAIL,
    ICON_INFO,
    ICON_LOAD,
    ICON_OK,
)

class MouserAPIRequest:
    """
    Base class for performing Mouser API requests.
    Handles GET/POST, error checking, and logging responses.
    """
    def __init__(self, operation, operations, body=None):
        self.operations = operations
        self.operation = operation
        self.method, url = self.operations.get(operation, (None, None))
        if self.method is None:
            raise ValueError(f"Unknown API operation: {operation}")
        api_key = os.getenv(ENVIRONMENT_VARIABLE_API_KEY_NAME)
        if not api_key:
            raise ValueError("Environment variable MOUSER_API_KEY not set!")
        self.log_url = f"{BASE_URL}{url}"
        self.url = f"{BASE_URL}{url}?apiKey={api_key}"
        self.body = body or {}
        self.response = None

    def run(self):
        """Execute the API request and print log messages."""
        print(f"\n-- API Request ({self.method}) {self.operation} --\n")
        print(f"{ICON_INFO}  Endpoint: {self.log_url}\n")

        try:
            if self.method == "GET":
                self.response = requests.get(self.url)
                
            elif self.method == "POST":
                print(f"{ICON_LOAD} Sending JSON body ({len(str(self.body))} chars)...\n")
                self.response = requests.post(self.url, json=self.body)
                
                if self.response.status_code != 200:
                    print(f"{ICON_FAIL} HTTP ERROR: {self.response.status_code}")
                    print(f"{ICON_FAIL} Server Response:")
                    try:
                        err_data = self.response.json()
                        print(json.dumps(err_data, indent=2))
                    except json.JSONDecodeError:
                        txt = self.response.text
                        print(txt[:500] + ("..." if len(txt) > 500 else ""))
                    return False

            print(f"{ICON_INFO}  HTTP Status: {self.response.status_code}\n")
            return self._is_success()
        
        except requests.RequestException as e:
            safe_error = str(e).replace(self.url, self.log_url)
            print(f"{ICON_FAIL}  API ERROR: {safe_error}")
            return False

    def get_response(self):
        """Return JSON response or raw text if JSON parsing fails."""
        if self.response is None:
            return {}
        try:
            return self.response.json()
        except Exception:
            return {"raw": self.response.text}

    def _is_success(self):
        """Check the API response for errors and print a summary."""
        data = self.get_response()

        if "Errors" in data and data["Errors"]:
            print("--- API RETURNED ERRORS ---")
            for err in data["Errors"]:
                print(f"{ICON_FAIL} {err}")
            return False

        print(f"{ICON_OK}  API returned no errors.\n")
        print(f"-------------------------------------\n")
        print("\n------ API Response Summary -----\n")

        # Log summary of cart data if available
        print(f"{ICON_BOX}  Cart Key:                      {data.get('CartKey', 'not provided')}")
        print(f"{ICON_INFO}  Currency Code:          {data.get('CurrencyCode', 'not provided')}")
        print(f"{ICON_INFO}  MerchandiseTotal:     {data.get('MerchandiseTotal', 'not provided')}")
        print(f"{ICON_INFO}  TotalItemCount:         {data.get('TotalItemCount', 'not provided')}")
        print(f"{ICON_INFO}  Additional Fees:         {data.get('additionalFeesTotal', 'not provided')}")

        print(f"-------------------------------------\n")
        return True


# ===========================
# CART REQUESTS
# ===========================
class MouserCartRequest(MouserAPIRequest):
    """
    Specific API request class for Mouser cart operations.
    Defines available operations like get, update, insert item, etc.
    """
    operations = {
        "get": ("GET", "/cart"),
        "update": ("POST", "/cart"),
        "insertitem": ("POST", "/cart/items/insert"),
        "updateitem": ("POST", "/cart/items/update"),
        "removeitem": ("POST", "/cart/item/remove"),
    }

    def __init__(self, operation, body=None):
        super().__init__(operation, self.operations, body)


# ===========================
# BOM HANDLING
# ===========================

__all__ = [name for name in globals() if not name.startswith("__")]

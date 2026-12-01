"""Mouser cart payload preparation and submission."""

import uuid

from .api import MouserCartRequest
from .constants import (
    CSV_MOUSER_COLUMN_NAME,
    CSV_QUANTITY_COLUMN_NAME,
    CSV_REFERENCE_COLUMN_NAME,
    ICON_BOX,
    ICON_FAIL,
    ICON_INFO,
    ICON_WARN,
)

class MouserOrderClient:
    """
    Handles preparation of order items from BOM data array and sends them to Mouser cart.
    """
    def process_request(self, req_type, operation, body=None):
        """Dispatch API requests based on request type."""
        if req_type == "cart":
            return MouserCartRequest(operation, body).run()
        else:
            raise ValueError("Unknown request type")

    def order_parts_from_data_array(self, data_array):
        """
        Convert data array to Mouser order items, apply multiplier, and insert into cart.
        """
        print("\n------- Preparing order item -------\n")
        print(f"{ICON_INFO}  Preparing order items")
        multiplier = data_array.pop("Multiplier", 1)
        try:
            multiplier = int(multiplier)
        except Exception:
            multiplier = 1
        mnr_col_name = data_array.pop("MNR_Column_Name", CSV_MOUSER_COLUMN_NAME)
        items = []
        print(f"{ICON_INFO}  Using order multiplier: {multiplier}\n")

        refs = data_array.get(CSV_REFERENCE_COLUMN_NAME, [])
        qtys = data_array.get(CSV_QUANTITY_COLUMN_NAME, [])
        extras = data_array.pop("ExtraQty", [])
        mnrs = data_array.get(mnr_col_name, [])
        row_count = min(len(refs), len(qtys), len(mnrs))

        for idx in range(row_count):
            mnr = mnrs[idx] if idx < len(mnrs) else ""
            if "~" in str(mnr):
                ref = refs[idx] if idx < len(refs) else "?"
                print(f"{ICON_WARN} Skipping {ref} due to excluded MNR: {mnr}")
                continue
            try:
                base_qty = int(qtys[idx])
            except Exception as e:
                print(f"{ICON_WARN} Skipping item {refs[idx] if idx < len(refs) else '?'} due to invalid quantity: {qtys[idx] if idx < len(qtys) else '?'} ({e})")
                continue
            extra_qty = 0
            if idx < len(extras):
                try:
                    extra_qty = int(extras[idx])
                except Exception:
                    extra_qty = 0
            items.append(
                {
                    "MouserPartNumber": mnr,
                    "Quantity": base_qty * multiplier + extra_qty,
                    "CustomerPartNumber": refs[idx] if idx < len(refs) else "",
                }
            )
        print(f"{ICON_INFO}  Prepared {len(items)} items for ordering.\n")
        print(f"-------------------------------------\n")
        if not items:
            print(f"{ICON_FAIL}  No order items prepared.\n")
            return False
        
        # Create cart payload and send to API
        body = {"CartKey": str(uuid.uuid4()), "CartItems": items}
        return self.process_request("cart", "insertitem", body)

__all__ = [name for name in globals() if not name.startswith("__")]

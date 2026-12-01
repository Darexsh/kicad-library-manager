"""HTTP access to EasyEDA's public component and 3D asset endpoints."""

import re
from urllib.parse import quote

import requests


_COMPONENT_ENDPOINT = "https://easyeda.com/api/products/{part_number}/components"
_OBJ_ENDPOINT = "https://modules.easyeda.com/3dmodel/{model_id}"
_STEP_ENDPOINT = "https://modules.easyeda.com/qAxj6KHrDKw4blvCG8QJPs7Y/{model_id}"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


class EasyedaClient:
    """Fetch component descriptions and optional 3D model files."""

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json, text/plain, */*",
                "User-Agent": _USER_AGENT,
                "Referer": "https://easyeda.com/",
            }
        )

    @staticmethod
    def normalize_part_number(part_number: str) -> str:
        normalized = part_number.strip().upper()
        if not re.fullmatch(r"C[0-9]+", normalized):
            raise ValueError(f"'{part_number}' is not a valid LCSC part number (for example C2040).")
        return normalized

    def get_component(self, part_number: str) -> dict:
        part_number = self.normalize_part_number(part_number)
        url = _COMPONENT_ENDPOINT.format(part_number=quote(part_number, safe=""))
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("success") is False:
            raise ValueError(f"EasyEDA returned no component data for {part_number}.")
        result = payload.get("result")
        if not isinstance(result, dict):
            raise ValueError(f"EasyEDA returned an unexpected response for {part_number}.")
        return result

    def get_3d_model(self, model_id: str) -> tuple[str | None, bytes | None]:
        safe_id = quote(str(model_id).strip(), safe="")
        if not safe_id:
            return None, None
        headers = {"User-Agent": _USER_AGENT}
        obj_response = self.session.get(
            _OBJ_ENDPOINT.format(model_id=safe_id),
            headers=headers,
            timeout=self.timeout,
        )
        obj_data = obj_response.text if obj_response.ok else None
        step_response = self.session.get(
            _STEP_ENDPOINT.format(model_id=safe_id),
            headers=headers,
            timeout=self.timeout,
        )
        step_data = step_response.content if step_response.ok else None
        if not obj_data and not step_data:
            raise ValueError(f"No downloadable 3D model was returned for ID {model_id}.")
        return obj_data, step_data

"""
Thin client for the Open-Meteo Historical Forecast API.
https://open-meteo.com/en/docs/historical-forecast-api
"""
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from app.config import settings, HOURLY_PARAMS


class WeatherAPIError(Exception):
    """Raised when the external weather API cannot be reached or returns an error."""


@retry(
    reraise=True,
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
)
def _get(client: httpx.Client, params: dict) -> dict:
    resp = client.get(settings.OPEN_METEO_BASE_URL, params=params)
    # Open-Meteo returns 4xx with a JSON {"reason": "..."} body on bad input —
    # surface that instead of retrying it (retry predicate only covers
    # TransportError / HTTPStatusError from raise_for_status on 5xx).
    if resp.status_code >= 400 and resp.status_code < 500:
        try:
            reason = resp.json().get("reason", resp.text)
        except ValueError:
            reason = resp.text
        raise WeatherAPIError(f"Open-Meteo rejected the request: {reason}")
    resp.raise_for_status()
    return resp.json()


def fetch_hourly_weather(
    latitude: float, longitude: float, start_date: str, end_date: str
) -> dict:
    """
    Fetch hourly weather for a single point and date range.

    Returns the raw JSON body from Open-Meteo. Raises WeatherAPIError on
    any failure (network, timeout, non-2xx, or malformed response) so the
    caller can translate it into a clean API error.
    """
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join(HOURLY_PARAMS),
        "timezone": "UTC",
    }
    try:
        with httpx.Client(timeout=settings.OPEN_METEO_TIMEOUT_SECONDS) as client:
            data = _get(client, params)
    except WeatherAPIError:
        raise
    except httpx.HTTPStatusError as exc:
        raise WeatherAPIError(
            f"Open-Meteo returned HTTP {exc.response.status_code}"
        ) from exc
    except httpx.TransportError as exc:
        raise WeatherAPIError(f"Could not reach Open-Meteo: {exc}") from exc

    if "hourly" not in data or "time" not in data.get("hourly", {}):
        raise WeatherAPIError("Open-Meteo response was missing hourly data")

    return data

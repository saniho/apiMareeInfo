"""Weather platform for apiMareeInfo."""
import logging
from typing import Any
from datetime import datetime, timezone

from homeassistant.components.weather import (
    WeatherEntity,
    Forecast,
    WeatherEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature, UnitOfSpeed, UnitOfPrecipitationDepth
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .apiMareeInfo import ApiMareeInfo
from .const import DOMAIN, __VERSION__

_LOGGER = logging.getLogger(__name__)


def _as_float(value: Any) -> float | None:
    """Convert an API value (often a string with a comma decimal) to float."""
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    """Convert an API value to int, rounding floats."""
    number = _as_float(value)
    return None if number is None else round(number)

CONDITION_MAP = {
    "c0000": "sunny",
    "c0010": "sunny",
    "c0020": "partlycloudy",
    "c0023": "partlycloudy",
    "c0025": "partlycloudy",
    "c0030": "cloudy",
    "c0043": "cloudy",
    "c0050": "cloudy",
    "c0055": "cloudy",
    "c0060": "cloudy",
    "c0061": "cloudy",
    "c0070": "cloudy",
    "c0080": "cloudy",
    "p0010": "rainy",
    "p0020": "rainy",
    "p0030": "rainy",
    "p0050": "rainy",
    "p0060": "rainy",
    "x3050": "rainy",
    "x3060": "rainy",
    "x7060": "rainy",
    "x8030": "rainy",
}

# Codes that may describe snow, but only when the temperature is cold enough.
SNOW_CONDITION_CODES = frozenset({"x3050", "x3060", "x7060", "x8030"})

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
):
    """Set up the weather platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    id_port = entry.entry_id
    async_add_entities([MareeWeather(coordinator, id_port)], True)


class MareeWeather(CoordinatorEntity[DataUpdateCoordinator[ApiMareeInfo]], WeatherEntity):
    """Representation of a weather entity."""

    _attr_has_entity_name = True
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_wind_speed_unit = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_native_precipitation_unit = UnitOfPrecipitationDepth.MILLIMETERS

    def __init__(self, coordinator: DataUpdateCoordinator[ApiMareeInfo], id_port: str):
        """Initialize the weather entity."""
        super().__init__(coordinator)
        self._id_port = id_port
        self._attr_supported_features = WeatherEntityFeature.FORECAST_HOURLY

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._id_port)},
            name=self.coordinator.data.get_device_name(),
            manufacturer="apiMareeInfo",
            model=(
                f"{self.coordinator.data.get_port_name()} "
                f"{self.coordinator.data.getcopyright()}"
            ),
            sw_version=__VERSION__,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def unique_id(self):
        """Return a unique_id for this entity."""
        return f"{self._id_port}_weather"

    @property
    def name(self):
        """Return the name of the entity."""
        return "Météo"

    def _get_current_data(self):
        """Get the current weather data."""
        # Try live data first
        live_data = self.coordinator.data.get_current_live_data()
        if live_data:
            return {
                "t": live_data.get("tempe"),
                "forcevnds": live_data.get("wind_speed"),
                "dirvdegres": live_data.get("wind_direction"),
                "pressure": live_data.get("pressure"),
                "nebu": live_data.get("weather_icon"),
                "visibility": live_data.get("visibility"),
            }

        previs = self.coordinator.data.get_forecast_data()
        if not previs:
            return None
        
        now = datetime.now(tz=timezone.utc).replace(tzinfo=None)
        # Find the closest forecast in the past or now
        closest_dt = None
        for dt in sorted(previs.keys()):
            if dt <= now:
                closest_dt = dt
            else:
                break
        
        if closest_dt:
            return previs[closest_dt]
        return list(previs.values())[0] if previs else None

    def _map_condition(self, nebu, target_dt=None, temperature=None):
        """Map the condition code to a Home Assistant weather condition."""
        if (
            nebu in SNOW_CONDITION_CODES
            and temperature is not None
            and temperature <= 2
        ):
            return "snowy"
        cond = CONDITION_MAP.get(nebu, "cloudy")
        if cond == "sunny":
            if target_dt is None:
                # Use sun.sun for current condition
                sun = self.hass.states.get("sun.sun")
                if sun and sun.state == "below_horizon":
                    return "clear-night"
            else:
                # For forecast, simple hour check as a fallback
                if target_dt.hour < 6 or target_dt.hour > 21:
                    return "clear-night"
        return cond

    @property
    def native_temperature(self):
        """Return the temperature."""
        data = self._get_current_data()
        if data:
            return data.get("t")
        return None

    @property
    def native_wind_speed(self):
        """Return the wind speed."""
        data = self._get_current_data()
        if data:
            return data.get("forcevnds")
        return None

    @property
    def wind_bearing(self):
        """Return the wind bearing."""
        data = self._get_current_data()
        if data:
            return data.get("dirvdegres")
        return None

    @property
    def humidity(self):
        """Return the humidity."""
        # Not available in current API?
        return None

    @property
    def cloud_coverage(self):
        """Return the cloud coverage."""
        data = self._get_current_data()
        if data:
            return data.get("nuagecouverture")
        return None

    @property
    def native_pressure(self):
        """Return the pressure."""
        data = self._get_current_data()
        if data:
            return data.get("pressure") or data.get("pression")
        return None

    @property
    def attribution(self):
        """Return the attribution."""
        return "Data provided by apiMareeInfo"

    @property
    def condition(self):
        """Return the current condition."""
        data = self._get_current_data()
        if data:
            return self._map_condition(
                data.get("nebu"), temperature=_as_float(data.get("t"))
            )
        return "cloudy"

    async def async_forecast_hourly(self) -> list[Forecast]:
        """Return the hourly forecast."""
        previs = self.coordinator.data.get_forecast_data()
        forecasts = []
        now = datetime.now(tz=timezone.utc).replace(tzinfo=None)
        for dt, data in previs.items():
            if dt < now:
                continue
            
            forecast = Forecast(
                datetime=dt.isoformat(),
                native_temperature=_as_float(data.get("t")),
                native_wind_speed=_as_float(data.get("forcevnds")),
                wind_bearing=_as_float(data.get("dirvdegres")),
                native_precipitation=_as_float(data.get("precipitation")),
                native_pressure=_as_float(
                    data.get("pressure") or data.get("pression")
                ),
                condition=self._map_condition(
                    data.get("nebu"), dt, _as_float(data.get("t"))
                ),
                cloud_coverage=_as_int(data.get("nuagecouverture")),
            )
            forecasts.append(forecast)
        return forecasts

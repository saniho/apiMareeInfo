"""API client for marine weather data (MeteoConsult, StormGlass)."""

from __future__ import annotations

import datetime
import logging
import math
from typing import Any

from .api_clients import ListePorts, MeteoMarine, MeteoMarineLive, StormIO  # noqa: F401
from .parsers import ParsedData, parse_meteo_marine, parse_storm_io
from .types import ForecastData, LiveForecastItemRaw, TideData

_LOGGER = logging.getLogger(__name__)

# Live precipitation risk (probability, %) threshold used to detect rain.
RAIN_RISK_THRESHOLD = 50


def _utc_now() -> datetime.datetime:
    """Return current UTC time as a naive datetime (for comparison with API data)."""
    return datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)


def _to_float(value: Any, default: float = 0.0) -> float:
    """Coerce an API numeric value to float, accepting comma decimals."""
    if value is None or value == "":
        return default
    try:
        result = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def _to_risk(value: Any) -> int:
    """Coerce and clamp a precipitation probability to 0-100."""
    risk = int(round(_to_float(value, 0.0)))
    return max(0, min(100, risk))


def _distance_km(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Return the great-circle distance between two points in kilometres."""
    radius = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(a))


class ApiMareeInfo:
    """Classe principale d'accès aux données marées et météo."""

    def __init__(self, version: str | None = None) -> None:
        self.version = version
        self._donnees: dict[str, TideData] = {}
        self._nomDuPort: str = ""
        self._dateCourante: datetime.datetime | None = None
        self._maxhours: int | None = None
        self._lat: float | None = None
        self._lng: float | None = None
        self._id: str | None = None
        self._name: str | None = None
        # The live API only accepts beach (type 50) or surf-spot (type 49)
        # ids. Port ids (type 48) make it return HTTP 500.
        self._live_id: str | None = None
        self._live_id_resolved: bool = False
        self._message: str = ""
        self._error: bool = False
        self._errorMessage: str = ""
        self._httptimerequest: datetime.datetime = _utc_now()
        self._meteofrance_precipitation: float = 0
        self._donneesPrevis: dict[datetime.datetime, ForecastData] = {}
        self._donneesPrevisLive: dict[datetime.datetime, LiveForecastItemRaw] = {}
        self._avis: list[dict[str, Any]] = []
        self._next_rain_source: str | None = None

    # ------------------------------------------------------------------
    # API fetching
    # ------------------------------------------------------------------

    async def _fetch_json(
        self,
        origine: str,
        info: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> dict[str, Any] | None:
        if origine == "MeteoMarine":
            api = MeteoMarine(self._lat, self._lng)  # type: ignore[arg-type]
            return await api.getdata(session)
        elif origine == "MeteoMarineLive":
            api_live = MeteoMarineLive(self._live_id or self._id)  # type: ignore[arg-type]
            return await api_live.getdata(session)
        elif origine == "stormio":
            api_storm = StormIO(self._lat, self._lng, info["stormkey"])  # type: ignore[arg-type, index]
            return await api_storm.getdata(session)
        return None

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    def setport(self, lat: float, lng: float) -> None:
        self._lat = lat
        self._lng = lng

    def setid(self, id: str) -> None:
        self._id = id

    def setname(self, name: str | None) -> None:
        self._name = name

    def setmaxhours(self, maxhours: int) -> None:
        self._maxhours = maxhours

    async def _resolve_live_id(self, session: Any | None = None) -> str | None:
        """Find the closest beach/spot id accepted by the live endpoint.

        The live forecast API rejects port ids (type 48) with HTTP 500. It
        only works with beach ids (type 50) and surf-spot ids (type 49), so
        search for the port name and pick the nearest compatible location.
        """
        if self._live_id_resolved:
            return self._live_id
        if self._lat is None or self._lng is None:
            return None

        # The tide API often returns a generic name ("Brest © SHOM"), and an
        # exact port name ("Brest - Le Moulin Blanc") only matches the port
        # itself. Try the full name first, then the parts around " - ".
        search_terms: list[str] = []
        for base in (self._name, self._nomDuPort):
            if not base:
                continue
            base = base.split("©")[0].strip()
            if not base:
                continue
            terms = [base]
            if " - " in base:
                left, right = base.split(" - ", 1)
                terms.extend([right.strip(), left.strip()])
            for term in terms:
                if len(term) >= 3 and term not in search_terms:
                    search_terms.append(term)

        searched = False
        for search_term in search_terms:
            try:
                result = await ListePorts().getlisteport(search_term, session)
            except Exception as err:  # pylint: disable=broad-except
                # Keep the flag unset so a transient failure is retried later.
                _LOGGER.warning(
                    "Unable to resolve live forecast id for %s: %s",
                    search_term,
                    err,
                )
                continue

            searched = True
            candidates: list[tuple[int, float, str]] = []
            for item in (result or {}).get("contenu", []):
                item_type = item.get("type")
                if item_type not in (49, 50) or item.get("id") is None:
                    continue
                try:
                    lat = float(item["lat"])
                    lon = float(item["lon"])
                except (KeyError, TypeError, ValueError):
                    continue
                # Beaches (type 50) are the live API's primary target, so prefer
                # them over surf spots when both are available.
                type_priority = 0 if item_type == 50 else 1
                candidates.append(
                    (
                        type_priority,
                        _distance_km(self._lat, self._lng, lat, lon),
                        str(item["id"]),
                    )
                )

            if candidates:
                self._live_id_resolved = True
                _, _, self._live_id = min(candidates)
                _LOGGER.debug(
                    "Resolved live forecast id %s for %s",
                    self._live_id,
                    search_term,
                )
                return self._live_id

        if searched:
            self._live_id_resolved = True
            _LOGGER.debug(
                "No beach or surf-spot found near %s for live data",
                self._name or self._nomDuPort,
            )
        return None

    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------

    async def getinformationport(
        self,
        jsondata: dict[str, Any] | None = None,
        origine: str = "MeteoMarine",
        info: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> None:
        self._donneesPrevisLive = {}
        if jsondata is None:
            jsondata = await self._fetch_json(origine, info, session)

        if origine == "MeteoMarine":
            parsed = parse_meteo_marine(jsondata or {}, self._lat, self._lng)
            self._apply_parsed(parsed)

            live_id = await self._resolve_live_id(session)
            if live_id:
                try:
                    live_jsondata = await self._fetch_json(
                        "MeteoMarineLive", session=session
                    )
                except Exception as err:
                    # Live observations are optional. A failure here must not hide
                    # the tide and hourly forecast data fetched above.
                    _LOGGER.warning(
                        "Live marine data unavailable for port %s (live id %s): %s",
                        self._id,
                        live_id,
                        err,
                    )
                else:
                    self._donneesPrevisLive = {}
                    if live_jsondata and "content" in live_jsondata and "forecasts" in live_jsondata["content"]:
                        for f in live_jsondata["content"]["forecasts"]:
                            dt = datetime.datetime.fromisoformat(f["datetime"])
                            self._donneesPrevisLive[dt.replace(tzinfo=None)] = f

        elif origine == "stormio":
            parsed = parse_storm_io(jsondata or {}, self._dateCourante)
            self._apply_parsed(parsed)
            self._dateCourante = _utc_now()
        else:
            raise RuntimeError("Data Origin unknown")

        self._httptimerequest = _utc_now()

    def _apply_parsed(self, parsed: ParsedData) -> None:
        """Apply parsed data to internal state."""
        self._nomDuPort = parsed.port_name
        self._dateCourante = parsed.date_courante
        self._avis = parsed.avis
        self._error = parsed.error
        self._errorMessage = parsed.error_message
        self._donnees = parsed.tides
        self._donneesPrevis = parsed.forecasts

    # ------------------------------------------------------------------
    # Raw data accessors
    # ------------------------------------------------------------------

    def get_port_name(self) -> str:
        if self._nomDuPort:
            return self._nomDuPort.split("©")[0].strip()
        return "Unknown"

    def get_device_name(self) -> str:
        """Return the device name, preferring the user-configured name.

        The tide station returned by the API (e.g. "Saint-Jean-de-Monts") is
        often not the place the user configured (e.g. "Plage des Demoiselles").
        """
        name = (self._name or "").strip() or self.get_port_name()
        if name.lower().startswith("maree"):
            return name
        return f"Maree {name}"

    def getcopyright(self) -> str:
        return "©SHOM"

    def get_full_port_name(self) -> str | None:
        return self._nomDuPort or None

    def get_current_date(self) -> datetime.datetime | None:
        return self._dateCourante

    def get_max_hours(self) -> int | None:
        return self._maxhours

    def get_lat(self) -> float | None:
        return self._lat

    def get_lng(self) -> float | None:
        return self._lng

    def getid(self) -> str | None:
        return self._id

    def get_http_request_time(self) -> datetime.datetime:
        return self._httptimerequest

    def get_tide_data(self) -> dict[str, TideData]:
        return self._donnees

    def get_forecast_data(self) -> dict[datetime.datetime, ForecastData]:
        return self._donneesPrevis

    def has_error(self) -> bool:
        return self._error

    def get_error_message(self) -> str:
        return self._errorMessage

    # ------------------------------------------------------------------
    # Derived data helpers
    # ------------------------------------------------------------------

    def get_next_rain(self) -> tuple[datetime.datetime | None, float]:
        """Return the next rain datetime and precipitation (mm).

        Live observations (5-minute probability of precipitation) take
        precedence over the hourly precipitation amount fallback.
        """
        now = _utc_now()
        self._next_rain_source = None

        for dt in sorted(self._donneesPrevisLive.keys()):
            if dt <= now:
                continue
            live = self._donneesPrevisLive[dt]
            if _to_risk(live.get("precip_risk", 0)) >= RAIN_RISK_THRESHOLD:
                precip = _to_float(live.get("precipitation", 0))
                self._next_rain_source = "live"
                return dt, precip

        for dt in sorted(self._donneesPrevis.keys()):
            forecast = self._donneesPrevis[dt]
            date_complete = forecast["dateComplete"]
            if date_complete <= now:
                continue
            precip = _to_float(forecast.get("precipitation", 0))
            if precip > 0:
                self._next_rain_source = "hourly"
                return date_complete, precip
        return None, 0

    def get_water_temperature(self) -> tuple[datetime.datetime | None, float | None]:
        """Return the next valid sea temperature and its forecast time.

        Some API entries have an empty/missing ``teau`` (typically the first
        incomplete hour). Skip them instead of exposing an empty value, then
        fall back to the most recent valid value if no future one exists.
        Comma decimals ("13,5") are normalised because Home Assistant rejects
        non-numeric states for temperature sensors.
        """
        now = _utc_now()
        fallback: tuple[datetime.datetime, float] | None = None
        for dt in sorted(self._donneesPrevis.keys()):
            forecast = self._donneesPrevis[dt]
            teau = forecast.get("teau")
            if isinstance(teau, str):
                teau = teau.strip().replace(",", ".")
            try:
                value = float(teau)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            if not math.isfinite(value):
                continue
            date_complete = forecast["dateComplete"]
            if date_complete > now:
                return date_complete, value
            fallback = (date_complete, value)
        _LOGGER.debug(
            "No valid sea temperature (forecasts=%s, live=%s)",
            len(self._donneesPrevis),
            len(self._donneesPrevisLive),
        )
        return fallback or (None, None)

    def get_1h_forecast(self) -> tuple[datetime.datetime, dict[str, str], str]:
        now = _utc_now()
        forecast: dict[str, str] = {}

        if self._donneesPrevisLive:
            sorted_keys = sorted(self._donneesPrevisLive.keys())
            start_time: datetime.datetime | None = None
            for k in sorted_keys:
                if k >= now - datetime.timedelta(seconds=120):
                    start_time = k
                    break

            if start_time:
                for i in range(0, 65, 5):
                    target_dt = start_time + datetime.timedelta(minutes=i)
                    if target_dt in self._donneesPrevisLive:
                        risk = _to_risk(
                            self._donneesPrevisLive[target_dt].get("precip_risk", 0)
                        )
                        forecast[f"{i} min"] = _label_risk(risk)
                    else:
                        forecast[f"{i} min"] = "Pas de valeur"
                return start_time, forecast, "MeteoConsult Live"

        start_time = now.replace(second=0, microsecond=0)
        start_time -= datetime.timedelta(minutes=start_time.minute % 5)

        for i in range(0, 65, 5):
            target_dt = start_time + datetime.timedelta(minutes=i)
            target_hour = target_dt.replace(minute=0, second=0, microsecond=0)
            if target_hour in self._donneesPrevis:
                mm = _to_float(self._donneesPrevis[target_hour].get("precipitation", 0))
                forecast[f"{i} min"] = _label_rain(mm)
            else:
                forecast[f"{i} min"] = "Pas de valeur"

        return start_time, forecast, "MeteoConsult Forecast (Hourly Sliding)"

    def get_current_rain_risk(self) -> int | None:
        """Return the current live precipitation probability (%), if any."""
        data = self.get_current_live_data()
        if not data:
            return None
        return _to_risk(data.get("precip_risk", 0))

    def get_rain_probability_forecast(self) -> dict[str, int]:
        """Return the live probability of rain (%) for the hourly slots."""
        if not self._donneesPrevisLive:
            return {}
        now = _utc_now()
        start_time: datetime.datetime | None = None
        for k in sorted(self._donneesPrevisLive.keys()):
            if k >= now - datetime.timedelta(seconds=120):
                start_time = k
                break
        if start_time is None:
            return {}

        probability: dict[str, int] = {}
        for i in range(0, 65, 5):
            target_dt = start_time + datetime.timedelta(minutes=i)
            if target_dt in self._donneesPrevisLive:
                probability[f"{i} min"] = _to_risk(
                    self._donneesPrevisLive[target_dt].get("precip_risk", 0)
                )
        return probability

    def get_rain_intensity_forecast(self) -> dict[str, float]:
        """Return the hourly forecast precipitation amount (mm) per slot."""
        now = _utc_now()
        start_time = now.replace(second=0, microsecond=0)
        start_time -= datetime.timedelta(minutes=start_time.minute % 5)

        intensity: dict[str, float] = {}
        for i in range(0, 65, 5):
            target_dt = start_time + datetime.timedelta(minutes=i)
            target_hour = target_dt.replace(minute=0, second=0, microsecond=0)
            if target_hour in self._donneesPrevis:
                intensity[f"{i} min"] = _to_float(
                    self._donneesPrevis[target_hour].get("precipitation", 0)
                )
        return intensity

    def get_rain_chance(self) -> int | None:
        now = _utc_now()
        if not self._donneesPrevisLive:
            return None
        for x in sorted(self._donneesPrevisLive.keys()):
            if x > now:
                return _to_risk(self._donneesPrevisLive[x].get("precip_risk", 0))
        return None

    def get_cloud_cover(self) -> int:
        now = _utc_now()
        for x in sorted(self._donneesPrevis.keys()):
            if x > now:
                val = self._donneesPrevis[x].get("nuagecouverture", 0)
                return int(val) if val else 0
        return 0

    def get_uv(self) -> int:
        now = _utc_now()
        for x in sorted(self._donneesPrevis.keys()):
            if x > now:
                val = self._donneesPrevis[x].get("uv", 0)
                return int(val) if val else 0
        return 0

    def get_current_live_data(self) -> LiveForecastItemRaw | None:
        if not self._donneesPrevisLive:
            return None
        now = _utc_now()
        closest_dt = min(self._donneesPrevisLive.keys(), key=lambda x: abs(x - now))
        if abs(closest_dt - now) > datetime.timedelta(minutes=15):
            return None
        return self._donneesPrevisLive[closest_dt]

    def get_current_water_level(self) -> tuple[float | None, str | None]:
        now = _utc_now()
        sorted_marees = sorted(self._donnees.values(), key=lambda x: x["dateComplete"])
        if not sorted_marees:
            return None, None

        previous_tide: TideData | None = None
        next_tide: TideData | None = None
        for maree in sorted_marees:
            if maree["dateComplete"] <= now:
                previous_tide = maree
            elif maree["dateComplete"] > now:
                next_tide = maree
                break

        if not previous_tide or not next_tide:
            return None, None

        duration = (next_tide["dateComplete"] - previous_tide["dateComplete"]).total_seconds()
        elapsed = (now - previous_tide["dateComplete"]).total_seconds()
        h_prev = float(previous_tide["hauteur"])
        h_next = float(next_tide["hauteur"])
        level = h_prev + (h_next - h_prev) * (1 - math.cos(math.pi * elapsed / duration)) / 2
        status = "Montante" if next_tide["etat"] == "PM" else "Descendante"
        return round(level, 2), status

    def get_weather_alert(self) -> str:
        if not self._avis:
            return "Aucun"
        for avis in self._avis:
            niveau = avis.get("niveau", 0)
            if isinstance(niveau, (int, float)) and niveau > 0:
                return str(avis.get("phrase", "Alerte météo"))
        return "Aucun"

    def get_pressure_forecast(self) -> tuple[str | None, dict[str, str]]:
        now = _utc_now()
        forecast: dict[str, str] = {}
        current_pressure: str | None = None

        all_data: dict[datetime.datetime, dict[str, Any]] = {k: dict(v) for k, v in self._donneesPrevis.items()}
        for dt, data in self._donneesPrevisLive.items():
            if "pressure" in data or "pression" in data:
                merged: dict[str, Any] = {**all_data.get(dt, {})}
                merged["pressure"] = data.get("pressure") or data.get("pression", "")
                all_data[dt] = merged

        sorted_keys = sorted(all_data.keys())
        for k in sorted_keys:
            val = all_data[k].get("pressure") or all_data[k].get("pression")
            if val:
                val_str = str(val)
                if k <= now:
                    current_pressure = val_str
                else:
                    forecast[k.isoformat()] = val_str

        if current_pressure is None and sorted_keys:
            fallback = all_data[sorted_keys[0]].get("pressure") or all_data[sorted_keys[0]].get("pression")
            current_pressure = str(fallback) if fallback else None

        return current_pressure, forecast

    def get_prochaine_grande_maree(self) -> TideData | None:
        """Return the next tide with coefficient >= 100, or None."""
        now = _utc_now()
        sorted_marees = sorted(self._donnees.values(), key=lambda x: x["dateComplete"])
        for maree in sorted_marees:
            coeff = maree.get("coeff", "")
            if coeff == "":
                continue
            try:
                coeff_int = int(coeff)
            except (ValueError, TypeError):
                continue
            if (
                maree["dateComplete"] > now
                and maree["etat"] == "PM"
                and coeff_int >= 100
            ):
                return maree
        return None

    def getnextmaree(
        self, indice: int = 1, maintenant: datetime.datetime | None = None
    ) -> TideData | None:
        """Return the Nth future tide."""
        i = 1
        if maintenant is None:
            maintenant = _utc_now()
        sorted_marees = sorted(self._donnees.values(), key=lambda x: x["dateComplete"])
        for maree in sorted_marees:
            if maintenant < maree["dateComplete"]:
                if indice == i:
                    return maree
                i += 1
        return None

    # ------------------------------------------------------------------
    # Status methods (return (state, attributes) for HA sensors)
    # ------------------------------------------------------------------

    def _base_attrs(self, with_http_update: bool = False) -> dict[str, Any]:
        """Build common status dict shared by every status method."""
        sc: dict[str, Any] = {
            "version": self.version,
            "attribution": "Data provided by apiMareeInfo",
            "last_update": datetime.datetime.now(tz=datetime.timezone.utc),
        }
        if with_http_update:
            sc["last_http_update"] = self._httptimerequest
        return sc

    def _get_data_source(self) -> str:
        return (
            "MeteoConsult Live"
            if self._donneesPrevisLive
            else "MeteoConsult Forecast (Hourly)"
        )

    def _get_live_or_forecast(
        self,
    ) -> tuple[LiveForecastItemRaw | ForecastData | None, str | None]:
        data = self.get_current_live_data()
        if data:
            return data, "MeteoConsult Live"
        now = _utc_now()
        for x in sorted(self._donneesPrevis.keys()):
            if x > now:
                return self._donneesPrevis[x], "MeteoConsult Forecast (Hourly)"
        return None, None

    def getstatus(self) -> tuple[str, dict[str, Any]]:
        status_counts: dict[str, Any] = {}
        status_counts["version"] = self.version

        if self._error:
            status_counts["message"] = self._errorMessage
            return "unavailable", status_counts

        status_counts["nomPort"] = self.get_port_name()
        status_counts["idPort"] = self.getid()
        status_counts["Copyright"] = self.getcopyright()
        status_counts["dateCourante"] = self._dateCourante

        for info in self._donnees.values():
            jour = info["jour"]
            nieme = info["nieme"]
            status_counts[f"horaire_{jour}_{nieme}"] = info["horaire"]
            status_counts[f"coeff_{jour}_{nieme}"] = info.get("coeff", "")
            status_counts[f"etat_{jour}_{nieme}"] = info["etat"]
            status_counts[f"hauteur_{jour}_{nieme}"] = info["hauteur"]
            status_counts[f"nb_maree_{jour}"] = (
                status_counts.get(f"nb_maree_{jour}", 0) + 1
            )

        for i in range(1, 3):
            pMaree = self.getnextmaree(i)
            if pMaree:
                status_counts[f"next_maree_{i}"] = pMaree["horaire"]
                status_counts[f"next_coeff_{i}"] = pMaree.get("coeff", "")
                status_counts[f"next_etat_{i}"] = pMaree["etat"]

        status_counts["timeLastCall"] = _utc_now()

        maxTime = _utc_now() + datetime.timedelta(
            hours=self.get_max_hours() or 6
        )
        dicoPrevis = [
            previs
            for maDate, previs in self._donneesPrevis.items()
            if _utc_now() <= maDate.replace(tzinfo=None) <= maxTime
        ]
        status_counts["prevision"] = dicoPrevis

        next_maree = self.getnextmaree(1)
        if next_maree:
            status_counts["message"] = (
                f"{next_maree['horaire']} ({next_maree['etat']}/{next_maree.get('coeff', '')})"
            )
            state = next_maree["horaire"]
        else:
            state = "unavailable"

        status_counts["last_update"] = datetime.datetime.now(tz=datetime.timezone.utc)
        status_counts["last_http_update"] = self._httptimerequest

        return state, status_counts

    def get_next_tide_state(self, pmbm: str = "") -> tuple[str, dict[str, Any]]:
        sc = self._base_attrs(with_http_update=True)

        next_maree = self.getnextmaree(1)
        if next_maree and next_maree["etat"] == pmbm:
            maree: TideData | None = next_maree
        else:
            maree = self.getnextmaree(2)

        if maree and maree["etat"] == pmbm:
            state = maree["horaire"]
            sc["coeff"] = maree.get("coeff", "")
            sc["hauteur"] = maree.get("hauteur", "")
        else:
            state = "unavailable"

        return state, sc

    def get_next_rain_status(self) -> tuple[datetime.datetime | str, dict[str, Any]]:
        sc = self._base_attrs(with_http_update=True)

        dateNextPluie, precipitation = self.get_next_rain()
        if dateNextPluie:
            dateNextPluieCh = dateNextPluie.strftime("%d/%m %H:%M")
            state: datetime.datetime | str = dateNextPluie
        else:
            dateNextPluieCh = ""
            state = "unavailable"

        source = self._next_rain_source
        if source is None and dateNextPluie is not None:
            source = "hourly"
        sc["source"] = source
        sc["prochainePluie"] = dateNextPluieCh
        sc["precipitation"] = precipitation
        sc["message"] = f"{dateNextPluieCh} - {precipitation} mm"

        _, forecast, _ = self.get_1h_forecast()
        sc["1_hour_forecast"] = forecast
        self._add_rain_attributes(sc)

        return state, sc

    def get_water_temp_status(self) -> tuple[float | None, dict[str, Any]]:
        sc = self._base_attrs(with_http_update=True)

        dateTemperatureEau, teau = self.get_water_temperature()
        # Never return the string "unavailable" for a numeric sensor: HA tries
        # to cast it to float and refuses to add the entity.
        state = teau if dateTemperatureEau else None

        sc["dateTemperatureEau"] = (
            dateTemperatureEau.strftime("%d/%m %H:%M") if dateTemperatureEau else ""
        )
        sc["teau"] = teau
        sc["data_source"] = self._get_data_source()
        sc["forecast_count"] = len(self._donneesPrevis)

        return state, sc

    def _add_rain_attributes(self, sc: dict[str, Any]) -> None:
        """Add additive rain attributes (probability vs intensity)."""
        sc["rain_risk_percent"] = self.get_current_rain_risk()
        sc["rain_probability_forecast"] = self.get_rain_probability_forecast()
        sc["rain_intensity_forecast"] = self.get_rain_intensity_forecast()

    def get_weather_status(self) -> tuple[str, dict[str, Any]]:
        sc = self._base_attrs(with_http_update=True)

        forecast_time_ref, forecast, source = self.get_1h_forecast()

        # The "next rain" sensor exposes the rain time (HH:MM) only when it
        # happens today; otherwise it is unavailable. The full 1h forecast
        # contract for the weather card remains untouched.
        next_rain_dt, _ = self.get_next_rain()
        now = _utc_now()
        if next_rain_dt and next_rain_dt.date() == now.date():
            state = next_rain_dt.strftime("%H:%M")
        else:
            state = "unavailable"

        sc["forecast_time_ref"] = forecast_time_ref.isoformat()
        sc["1_hour_forecast"] = forecast
        sc["data_source"] = source
        self._add_rain_attributes(sc)

        return state, sc

    def get_rain_chance_status(self) -> tuple[int | None, dict[str, Any]]:
        sc = self._base_attrs()
        state = self.get_rain_chance()
        sc["data_source"] = self._get_data_source()
        return state, sc

    def get_cloud_cover_status(self) -> tuple[int, dict[str, Any]]:
        sc = self._base_attrs()
        state = self.get_cloud_cover()
        sc["data_source"] = "MeteoConsult Forecast (Hourly)"
        return state, sc

    def get_uv_status(self) -> tuple[int, dict[str, Any]]:
        sc = self._base_attrs()
        state = self.get_uv()
        sc["data_source"] = "MeteoConsult Forecast (Hourly)"
        return state, sc

    def get_weather_alert_status(self) -> tuple[str, dict[str, Any]]:
        sc = self._base_attrs()
        state = self.get_weather_alert()
        sc["data_source"] = "MeteoConsult"
        return state, sc

    def get_pressure_status(self) -> tuple[str | None, dict[str, Any]]:
        sc = self._base_attrs()
        state, forecast = self.get_pressure_forecast()
        sc["pressure_forecast"] = forecast
        sc["data_source"] = self._get_data_source()
        return state, sc

    def get_wave_status(self) -> tuple[str | None, dict[str, Any]]:
        sc = self._base_attrs()
        data, source = self._get_live_or_forecast()
        if data:
            is_live = source == "MeteoConsult Live"
            state = str(data.get("wave_height" if is_live else "hauteurvague", "")) or None
            sc["wave_height_max"] = str(data.get("wave_height_max" if is_live else "hauteurmerv", ""))
            sc["wave_direction"] = str(data.get("wave_direction" if is_live else "dirhouledegres", ""))
            sc["swell_height"] = str(data.get("swell_height" if is_live else "hauteurhoule", ""))
            if is_live:
                sc["sea_code"] = data.get("sea_code")
                sc["wave_direction_deg"] = data.get("wave_direction")
            sc["data_source"] = source
        else:
            state = None
        return state, sc

    def get_wind_status(self) -> tuple[str | None, dict[str, Any]]:
        sc = self._base_attrs()
        data, source = self._get_live_or_forecast()
        if data:
            is_live = source == "MeteoConsult Live"
            state = str(data.get("wind_speed" if is_live else "forcevnds", "")) or None
            sc["wind_gust"] = str(data.get("wind_gust" if is_live else "rafvnds", ""))
            sc["wind_direction"] = str(data.get("wind_direction" if is_live else "dirvdegres", ""))
            sc["data_source"] = source
        else:
            state = None
        return state, sc

    def get_air_temp_status(self) -> tuple[str | None, dict[str, Any]]:
        sc = self._base_attrs()
        data, source = self._get_live_or_forecast()
        if data:
            is_live = source == "MeteoConsult Live"
            state = str(data.get("tempe" if is_live else "t", "")) or None
            if is_live:
                sc["tempe_felt"] = data.get("tempe_felt")
            sc["data_source"] = source
        else:
            state = None
        return state, sc

    def get_visibility_status(self) -> tuple[float | None, dict[str, Any]]:
        sc = self._base_attrs()
        data = self.get_current_live_data()
        if data:
            raw = data.get("visibility")
            state = float(raw) if raw else None
            sc["data_source"] = "MeteoConsult Live"
        else:
            state = None
        return state, sc

    def get_water_level_status(self) -> tuple[float | None, dict[str, Any]]:
        sc = self._base_attrs()
        level, status = self.get_current_water_level()
        if level is not None:
            state = level
            sc["tide_status"] = status
            sc["data_source"] = "Calculated (Sinusoidal Interpolation)"
        else:
            # None (unknown) instead of "unavailable": this is a numeric sensor.
            state = None
        return state, sc

    def get_prochaine_grande_maree_status(self) -> tuple[str, dict[str, Any]]:
        sc = self._base_attrs(with_http_update=True)

        if self._error:
            return "unavailable", sc

        maree = self.get_prochaine_grande_maree()
        if maree is None:
            return "unavailable", sc

        dt = maree["dateComplete"]
        now = _utc_now()
        delta = dt - now
        days = delta.days
        hours, remainder = divmod(delta.seconds, 3600)
        minutes = remainder // 60
        if days > 0:
            delai = f"{days}j {hours}h {minutes}min"
        else:
            delai = f"{hours}h {minutes}min"

        state = dt.strftime("%Y-%m-%dT%H:%M:%S")
        sc["coefficient"] = maree.get("coeff", "")
        sc["type"] = "haute"
        sc["hauteur"] = maree.get("hauteur", "")
        sc["delai"] = delai
        sc["horaire"] = maree["horaire"]
        sc["data_source"] = "MeteoConsult"

        return state, sc


# ------------------------------------------------------------------
# Label helpers
# ------------------------------------------------------------------

def _label_risk(risk: int) -> str:
    # Labels are capped to the vocabulary understood by the weather card.
    if risk == 0:
        return "Temps sec"
    if risk <= 25:
        return "Pluie faible"
    if risk <= 50:
        return "Pluie modérée"
    return "Pluie forte"


def _label_rain(mm: float) -> str:
    if mm == 0:
        return "Temps sec"
    if mm <= 1:
        return "Pluie faible"
    if mm <= 4:
        return "Pluie modérée"
    return "Pluie forte"

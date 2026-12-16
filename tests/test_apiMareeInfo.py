"""Comprehensive tests for apiMareeInfo module."""

import asyncio
import copy
import datetime
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.apimareeinfo.api_clients import (
    ListePorts,
    MeteoMarine,
    MeteoMarineLive,
    StormIO,
)
from custom_components.apimareeinfo.apiMareeInfo import ApiMareeInfo


# ============================================================
# ListePorts tests
# ============================================================
class TestListePorts:
    """Tests for ListePorts class."""

    @pytest.mark.asyncio
    async def test_getjson_calls_async_fetch(self):
        """Test that getjson delegates to async_fetch_json."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"contenu": []}
            lp = ListePorts()
            result = await lp.getjson("http://example.com", params={"q": "test"})

            mock_fetch.assert_called_once_with(
                "http://example.com",
                session=None,
                params={"q": "test"},
                source_name="ListePorts",
            )
            assert result == {"contenu": []}

    @pytest.mark.asyncio
    async def test_getlisteport_builds_correct_url_and_params(self):
        """Test that getlisteport builds correct URL and params."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"contenu": [{"nom": "Saint-Malo"}]}
            lp = ListePorts()
            await lp.getlisteport("Saint-Malo")

            call_args = mock_fetch.call_args
            assert "recherche.php" in call_args[0][0]
            assert call_args[1]["params"] == {"rech": "Saint-Malo"}

    @pytest.mark.asyncio
    async def test_getlisteport_passes_session(self):
        """Test that getlisteport passes session to async_fetch_json."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"contenu": []}
            lp = ListePorts()
            mock_session = MagicMock()
            await lp.getlisteport("test", session=mock_session)

            assert mock_fetch.call_args[1]["session"] == mock_session


# ============================================================
# MeteoMarine tests
# ============================================================
class TestMeteoMarine:
    """Tests for MeteoMarine class."""

    def test_init_builds_correct_url(self):
        """Test that URL is built correctly from lat/lng."""
        mm = MeteoMarine("48.5", "-2.0")
        assert "lat=48.5" in mm._url
        assert "lon=-2.0" in mm._url
        assert "previsionsSpot.php" in mm._url

    @pytest.mark.asyncio
    async def test_getdata_calls_async_fetch(self):
        """Test that getdata delegates to async_fetch_json."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"contenu": {"marees": []}}
            mm = MeteoMarine("48.5", "-2.0")
            await mm.getdata()

            mock_fetch.assert_called_once()
            assert "48.5" in mock_fetch.call_args[0][0]

    @pytest.mark.asyncio
    async def test_getdata_passes_session(self):
        """Test that getdata passes session correctly."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {}
            mm = MeteoMarine("48.5", "-2.0")
            mock_session = MagicMock()
            await mm.getdata(session=mock_session)

            assert mock_fetch.call_args[1]["session"] == mock_session


# ============================================================
# MeteoMarineLive tests
# ============================================================
class TestMeteoMarineLive:
    """Tests for MeteoMarineLive class."""

    def test_init_stores_id_port(self):
        """Test that id_port is stored."""
        mml = MeteoMarineLive("12345")
        assert mml._id_port == "12345"

    @pytest.mark.asyncio
    async def test_getdata_builds_url_with_today(self):
        """Test that URL contains today's date."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"content": {"forecasts": []}}
            mml = MeteoMarineLive("12345")
            await mml.getdata()

            url = mock_fetch.call_args[0][0]
            today = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d")
            assert today in url
            assert "12345" in url


# ============================================================
# StormIO tests
# ============================================================
class TestStormIO:
    """Tests for StormIO class."""

    def test_init_stores_credentials(self):
        """Test that credentials are stored."""
        sio = StormIO("48.5", "-2.0", "key123")
        assert sio._lat == "48.5"
        assert sio._lng == "-2.0"
        assert sio._storm_key == "key123"

    @pytest.mark.asyncio
    async def test_getdata_sends_auth_header(self):
        """Test that Authorization header is sent."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"data": []}
            sio = StormIO("48.5", "-2.0", "key123")
            await sio.getdata()

            headers = mock_fetch.call_args[1]["headers"]
            assert headers == {"Authorization": "key123"}

    @pytest.mark.asyncio
    async def test_getdata_uses_600s_timeout(self):
        """Test that StormIO uses 600s timeout."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"data": []}
            sio = StormIO("48.5", "-2.0", "key123")
            await sio.getdata()

            assert mock_fetch.call_args[1]["timeout"] == 600

    @pytest.mark.asyncio
    async def test_getdata_includes_date_range(self):
        """Test that start/end params include 2-day range."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"data": []}
            sio = StormIO("48.5", "-2.0", "key123")
            await sio.getdata()

            params = mock_fetch.call_args[1]["params"]
            assert "lat" in params
            assert "lng" in params
            assert "start" in params
            assert "end" in params

    @pytest.mark.asyncio
    async def test_getdata_no_error_return(self):
        """Test that StormIO no longer passes error_return."""
        with patch("custom_components.apimareeinfo.api_clients.async_fetch_json", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = {"data": []}
            sio = StormIO("48.5", "-2.0", "key123")
            await sio.getdata()

            assert "error_return" not in mock_fetch.call_args[1]


# ============================================================
# ApiMareeInfo tests
# ============================================================
class TestApiMareeInfo:
    """Tests for ApiMareeInfo main class."""

    def test_init_defaults(self):
        """Test default initialization values."""
        api = ApiMareeInfo()
        assert api._donnees == {}
        assert api._nomDuPort == ""
        assert api._error is False
        assert api._errorMessage == ""
        assert api._donneesPrevis == {}
        assert api._donneesPrevisLive == {}

    def test_setport(self):
        """Test setport stores lat/lng."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        assert api.get_lat() == 48.5
        assert api.get_lng() == -2.0

    def test_setid(self):
        """Test setid stores id."""
        api = ApiMareeInfo()
        api.setid("12345")
        assert api.getid() == "12345"

    def test_setmaxhours(self):
        """Test setmaxhours stores value."""
        api = ApiMareeInfo()
        api.setmaxhours(12)
        assert api.get_max_hours() == 12

    def test_get_port_name_returns_clean_name(self):
        """Test that port name strips copyright."""
        api = ApiMareeInfo()
        api._nomDuPort = "Saint-Malo©SHOM"
        assert api.get_port_name() == "Saint-Malo"

    def test_get_port_name_returns_unknown_when_none(self):
        """Test that Unknown is returned when no port name."""
        api = ApiMareeInfo()
        assert api.get_port_name() == "Unknown"

    def test_get_device_name_uses_configured_name(self):
        """The device must be named after the configured place, not the station."""
        api = ApiMareeInfo()
        api._nomDuPort = "Saint-Jean-de-Monts © SHOM"
        api.setname("Plage des Demoiselles")
        assert api.get_device_name() == "Maree Plage des Demoiselles"

    def test_get_device_name_falls_back_to_station(self):
        """Without a configured name, the tide station is used."""
        api = ApiMareeInfo()
        api._nomDuPort = "Saint-Jean-de-Monts © SHOM"
        assert api.get_device_name() == "Maree Saint-Jean-de-Monts"

    def test_get_device_name_does_not_duplicate_prefix(self):
        """A name already starting with 'Maree' is kept as-is."""
        api = ApiMareeInfo()
        api.setname("Maree du port")
        assert api.get_device_name() == "Maree du port"

    def test_getcopyright(self):
        """Test copyright returns SHOM."""
        api = ApiMareeInfo()
        assert api.getcopyright() == "©SHOM"

    def test_get_full_port_name(self):
        """Test full port name is returned as-is."""
        api = ApiMareeInfo()
        api._nomDuPort = "Saint-Malo©SHOM"
        assert api.get_full_port_name() == "Saint-Malo©SHOM"

    def test_has_error_and_get_error_message(self):
        """Test error state getters."""
        api = ApiMareeInfo()
        assert api.has_error() is False
        assert api.get_error_message() == ""

        api._error = True
        api._errorMessage = "Test error"
        assert api.has_error() is True
        assert api.get_error_message() == "Test error"

    def test_get_http_request_time(self):
        """Test that HTTP request time is set."""
        api = ApiMareeInfo()
        before = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._httptimerequest = before
        after = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        assert before <= api.get_http_request_time() <= after

    def test_get_tide_data_returns_donnees(self):
        """Test that get_tide_data returns _donnees."""
        api = ApiMareeInfo()
        api._donnees = {"test": "data"}
        assert api.get_tide_data() == {"test": "data"}

    def test_get_forecast_data_returns_previsions(self):
        """Test that get_forecast_data returns _donneesPrevis."""
        api = ApiMareeInfo()
        api._donneesPrevis = {"test": "forecast"}
        assert api.get_forecast_data() == {"test": "forecast"}


class TestApiMareeInfoGetJson:
    """Tests for ApiMareeInfo.getjson routing."""

    @pytest.mark.asyncio
    async def test_getjson_meteomarine(self):
        """Test _fetch_json routes to MeteoMarine."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)

        with patch("custom_components.apimareeinfo.apiMareeInfo.MeteoMarine") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.getdata = AsyncMock(return_value={"data": "test"})
            mock_cls.return_value = mock_instance

            result = await api._fetch_json("MeteoMarine")
            assert result == {"data": "test"}

    @pytest.mark.asyncio
    async def test_getjson_meteomarinelive(self):
        """Test _fetch_json routes to MeteoMarineLive."""
        api = ApiMareeInfo()
        api.setid("12345")

        with patch("custom_components.apimareeinfo.apiMareeInfo.MeteoMarineLive") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.getdata = AsyncMock(return_value={"content": {}})
            mock_cls.return_value = mock_instance

            result = await api._fetch_json("MeteoMarineLive")
            assert result == {"content": {}}

    @pytest.mark.asyncio
    async def test_getjson_stormio(self):
        """Test _fetch_json routes to StormIO."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)

        with patch("custom_components.apimareeinfo.apiMareeInfo.StormIO") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.getdata = AsyncMock(return_value={"data": []})
            mock_cls.return_value = mock_instance

            result = await api._fetch_json("stormio", info={"stormkey": "key123"})
            assert result == {"data": []}


class TestLiveIdResolution:
    """Tests for resolving a live-compatible beach/spot id."""

    @pytest.mark.asyncio
    async def test_picks_beach_and_ignores_ports(self):
        """Port ids (type 48) must be ignored; beaches are preferred."""
        api = ApiMareeInfo()
        api.setport(48.3917, -4.4283)
        api.setname("Brest - Le Moulin Blanc")
        api._nomDuPort = "Brest © SHOM - Heures Locales"

        found = {
            "contenu": [
                {"id": 218, "type": 48, "nom": "Port", "lat": 48.3917, "lon": -4.4283},
                {"id": 1822, "type": 49, "nom": "Spot", "lat": 48.39, "lon": -4.43},
                {"id": 80, "type": 50, "nom": "Plage", "lat": 48.3976, "lon": -4.42887},
            ]
        }
        with patch(
            "custom_components.apimareeinfo.apiMareeInfo.ListePorts.getlisteport",
            new_callable=AsyncMock,
            return_value=found,
        ) as mock_search:
            assert await api._resolve_live_id() == "80"
            # The configured name is used, not the generic tide API name.
            mock_search.assert_awaited_once_with("Brest - Le Moulin Blanc", None)
            # Resolution is cached: no second search.
            assert await api._resolve_live_id() == "80"
            mock_search.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_falls_back_to_name_part_after_dash(self):
        """An exact port name only matches the port; retry with the suffix."""
        api = ApiMareeInfo()
        api.setport(48.3917, -4.4283)
        api.setname("Brest - Le Moulin Blanc")

        async def fake_search(term, session=None):
            if term == "Brest - Le Moulin Blanc":
                return {"contenu": [{"id": 218, "type": 48, "nom": "Port", "lat": 48.3917, "lon": -4.4283}]}
            return {"contenu": [{"id": 80, "type": 50, "nom": "Plage", "lat": 48.3976, "lon": -4.42887}]}

        with patch(
            "custom_components.apimareeinfo.apiMareeInfo.ListePorts.getlisteport",
            new=AsyncMock(side_effect=fake_search),
        ) as mock_search:
            assert await api._resolve_live_id() == "80"
            assert mock_search.await_count == 2
            assert mock_search.await_args_list[1].args[0] == "Le Moulin Blanc"

    @pytest.mark.asyncio
    async def test_returns_none_without_compatible_location(self):
        """Only ports found nearby means live data is unavailable."""
        api = ApiMareeInfo()
        api.setport(48.3917, -4.4283)
        api._nomDuPort = "Brest - Le Moulin Blanc"

        found = {
            "contenu": [
                {"id": 218, "type": 48, "nom": "Port", "lat": 48.3917, "lon": -4.4283}
            ]
        }
        with patch(
            "custom_components.apimareeinfo.apiMareeInfo.ListePorts.getlisteport",
            new_callable=AsyncMock,
            return_value=found,
        ):
            assert await api._resolve_live_id() is None
            assert api._live_id is None


class TestApiMareeInfoGetInformationPort:
    """Tests for getinformationport parsing."""

    @pytest.mark.asyncio
    async def test_live_feed_failure_preserves_tides(self, sjm_meteomarine_data):
        """An optional live feed outage must not invalidate the tide forecast."""
        api = ApiMareeInfo()
        api.setid("190")

        async def fake_fetch(source, info=None, session=None):
            if source == "MeteoMarineLive":
                raise RuntimeError("Live feed HTTP 500")
            return None

        api._fetch_json = fake_fetch  # type: ignore[method-assign]

        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        assert api.has_error() is False
        assert api.get_tide_data()
        assert api.get_forecast_data()
        assert api._donneesPrevisLive == {}

    @pytest.mark.asyncio
    async def test_refresh_keeps_previous_forecasts_until_replaced(
        self, sjm_meteomarine_data
    ):
        """A refresh must not clear forecasts while waiting for the network."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        # Skip live beach-id resolution: it performs its own HTTP lookup.
        api._live_id_resolved = True
        await api.getinformationport(
            jsondata=sjm_meteomarine_data, origine="MeteoMarine"
        )
        previous = api.get_forecast_data()
        assert previous

        new_data = copy.deepcopy(sjm_meteomarine_data)
        new_data["contenu"]["previs"]["detail"][0]["t"] = "99"
        started = asyncio.Event()
        resume = asyncio.Event()

        async def blocking_fetch(source, info=None, session=None):
            started.set()
            await resume.wait()
            return new_data

        with patch.object(api, "_fetch_json", side_effect=blocking_fetch):
            task = asyncio.create_task(
                api.getinformationport(origine="MeteoMarine")
            )
            await started.wait()
            assert api.get_forecast_data() is previous
            resume.set()
            await task

        refreshed = api.get_forecast_data()
        assert refreshed is not previous
        assert next(iter(refreshed.values()))["t"] == "99"

    @pytest.mark.asyncio
    async def test_parse_meteomarine_data(self, sjm_meteomarine_data):
        """Test parsing of real MeteoMarine data."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(6)
        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        assert api.has_error() is False
        assert api.get_port_name() != "Unknown"
        assert len(api.get_tide_data()) > 0
        assert len(api.get_forecast_data()) > 0

    @pytest.mark.asyncio
    async def test_parse_meteomarine_empty_marees(self, empty_meteomarine_data):
        """Test handling of empty tide data."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        await api.getinformationport(jsondata=empty_meteomarine_data, origine="MeteoMarine")

        assert api.has_error() is True
        assert "No tide data" in api.get_error_message()

    @pytest.mark.asyncio
    async def test_parse_meteomarine_error_data(self, error_meteomarine_data):
        """Test handling of error response."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        await api.getinformationport(jsondata=error_meteomarine_data, origine="MeteoMarine")

        assert api.has_error() is True

    @pytest.mark.asyncio
    async def test_parse_stormio_data(self, sjm_stormglass_data):
        """Test parsing of StormGlass data."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(6)
        await api.getinformationport(jsondata=sjm_stormglass_data, origine="stormio")

        assert api.has_error() is False
        assert len(api.get_tide_data()) > 0

    @pytest.mark.asyncio
    async def test_parse_stormio_error(self, error_stormglass_data):
        """Test handling of StormGlass error."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        await api.getinformationport(jsondata=error_stormglass_data, origine="stormio")

        assert api.has_error() is True
        assert "Invalid API key" in api.get_error_message()

    @pytest.mark.asyncio
    async def test_unknown_origine_raises(self):
        """Test that unknown origine raises RuntimeError."""
        api = ApiMareeInfo()
        with pytest.raises(RuntimeError, match="Data Origin unknown"):
            await api.getinformationport(jsondata={}, origine="unknown")

    @pytest.mark.asyncio
    async def test_meteomarine_parses_tide_structure(self, sjm_meteomarine_data):
        """Test that tide data is parsed into correct structure."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(6)
        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        info = api.get_tide_data()
        for key, maree in info.items():
            assert "coeff" in maree
            assert "hauteur" in maree
            assert "horaire" in maree
            assert "etat" in maree
            assert "dateComplete" in maree
            assert maree["etat"] in ("PM", "BM")

    @pytest.mark.asyncio
    async def test_meteomarine_parses_forecast_structure(self, sjm_meteomarine_data):
        """Test that forecast data is parsed into correct structure."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(6)
        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        previs = api.get_forecast_data()
        for dt, data in previs.items():
            assert isinstance(dt, datetime.datetime)
            assert "forcevnds" in data
            assert "t" in data
            assert "precipitation" in data
            assert "pressure" in data or "pression" in data


class TestApiMareeInfoGetters:
    """Tests for ApiMareeInfo data getter methods."""

    @pytest.mark.asyncio
    async def test_get_next_rain_with_rain(self, sjm_meteomarine_data):
        """Test get_next_rain finds next rain."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(24)
        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        date, precipitation = api.get_next_rain()
        # Result depends on fixture data - either (datetime, mm) or (None, 0)
        if date is not None:
            assert isinstance(date, datetime.datetime)
            assert precipitation >= 0

    @pytest.mark.asyncio
    async def test_get_water_temperature(self, sjm_meteomarine_data):
        """Test get_water_temperature returns water temperature."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(24)
        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        date, temp = api.get_water_temperature()
        if date is not None:
            assert isinstance(date, datetime.datetime)

    def test_get_water_temperature_skips_empty_value(self):
        """An incomplete first hour must not hide the next valid temperature."""
        from custom_components.apimareeinfo.apiMareeInfo import _utc_now

        api = ApiMareeInfo()
        now = _utc_now()
        api._donneesPrevis = {
            now + datetime.timedelta(hours=1): {
                "dateComplete": now + datetime.timedelta(hours=1),
                "teau": "",
            },
            now + datetime.timedelta(hours=2): {
                "dateComplete": now + datetime.timedelta(hours=2),
                "teau": "13",
            },
        }

        date, temp = api.get_water_temperature()
        assert date == now + datetime.timedelta(hours=2)
        assert temp == 13.0

    def test_get_water_temperature_normalises_comma_decimal(self):
        """French comma decimals must be converted for HA numeric sensors."""
        from custom_components.apimareeinfo.apiMareeInfo import _utc_now

        api = ApiMareeInfo()
        now = _utc_now()
        api._donneesPrevis = {
            now + datetime.timedelta(hours=1): {
                "dateComplete": now + datetime.timedelta(hours=1),
                "teau": "13,5",
            },
        }

        _, temp = api.get_water_temperature()
        assert temp == 13.5

    def test_get_water_temperature_falls_back_to_past_value(self):
        """With no future value left, return the latest valid one."""
        from custom_components.apimareeinfo.apiMareeInfo import _utc_now

        api = ApiMareeInfo()
        now = _utc_now()
        api._donneesPrevis = {
            now - datetime.timedelta(hours=2): {
                "dateComplete": now - datetime.timedelta(hours=2),
                "teau": "12",
            },
            now - datetime.timedelta(hours=1): {
                "dateComplete": now - datetime.timedelta(hours=1),
                "teau": "12.5",
            },
        }

        date, temp = api.get_water_temperature()
        assert date == now - datetime.timedelta(hours=1)
        assert temp == 12.5

    @pytest.mark.asyncio
    async def test_get_cloud_cover(self, sjm_meteomarine_data):
        """Test get_cloud_cover returns a value."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(24)
        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        cover = api.get_cloud_cover()
        assert isinstance(cover, (int, float))

    @pytest.mark.asyncio
    async def test_get_weather_alert_no_avis(self):
        """Test get_weather_alert returns Aucun when no avis."""
        api = ApiMareeInfo()
        api._avis = []
        assert api.get_weather_alert() == "Aucun"

    @pytest.mark.asyncio
    async def test_get_weather_alert_with_alert(self):
        """Test get_weather_alert returns alert phrase."""
        api = ApiMareeInfo()
        api._avis = [{"niveau": 2, "phrase": "Vent violent"}]
        assert api.get_weather_alert() == "Vent violent"

    @pytest.mark.asyncio
    async def test_get_weather_alert_no_alert(self):
        """Test get_weather_alert returns Aucun when niveau=0."""
        api = ApiMareeInfo()
        api._avis = [{"niveau": 0, "phrase": "Pas de souci"}]
        assert api.get_weather_alert() == "Aucun"

    @pytest.mark.asyncio
    async def test_get_pressure_forecast(self, sjm_meteomarine_data):
        """Test get_pressure_forecast returns pressure data."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(24)
        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        current, forecast = api.get_pressure_forecast()
        # current should be a string (hPa) or None
        assert current is None or isinstance(current, str)

    @pytest.mark.asyncio
    async def test_get_rain_chance(self):
        """Test get_rain_chance returns None when live data is unavailable."""
        api = ApiMareeInfo()
        api._donneesPrevisLive = {}
        chance = api.get_rain_chance()
        assert chance is None


class TestApiMareeInfoWaterLevel:
    """Tests for water level interpolation."""

    @pytest.mark.asyncio
    async def test_get_current_water_level_with_data(self, sjm_meteomarine_data):
        """Test water level calculation with real data."""
        api = ApiMareeInfo()
        api.setport(48.5, -2.0)
        api.setmaxhours(24)
        await api.getinformationport(jsondata=sjm_meteomarine_data, origine="MeteoMarine")

        level, status = api.get_current_water_level()
        if level is not None:
            assert isinstance(level, float)
            assert status in ("Montante", "Descendante")

    def test_get_current_water_level_no_data(self):
        """Test water level with no tide data."""
        api = ApiMareeInfo()
        api._donnees = {}
        level, status = api.get_current_water_level()
        assert level is None
        assert status is None


class TestGetProchaineGrandeMaree:
    """Tests for get_prochaine_grande_maree method."""

    def test_returns_grande_maree_when_available(self):
        """Test that it finds next tide with coef >= 100."""
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._donnees = {
            "horaire_0_0": {
                "coeff": 85,
                "hauteur": 5.5,
                "horaire": "06:30",
                "etat": "PM",
                "nieme": 0,
                "jour": 0,
                "date": "2024-01-15T06:30:00",
                "dateComplete": now + datetime.timedelta(hours=2),
            },
            "horaire_1_0": {
                "coeff": 105,
                "hauteur": 6.8,
                "horaire": "18:55",
                "etat": "PM",
                "nieme": 0,
                "jour": 1,
                "date": "2024-01-16T18:55:00",
                "dateComplete": now + datetime.timedelta(days=1, hours=6),
            },
        }
        result = api.get_prochaine_grande_maree()
        assert result is not None
        assert result["coeff"] == 105
        assert result["etat"] == "PM"

    def test_returns_none_when_no_grande_maree(self):
        """Test that it returns None when no coef >= 100."""
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._donnees = {
            "horaire_0_0": {
                "coeff": 85,
                "hauteur": 5.5,
                "horaire": "06:30",
                "etat": "PM",
                "nieme": 0,
                "jour": 0,
                "date": "2024-01-15T06:30:00",
                "dateComplete": now + datetime.timedelta(hours=2),
            },
        }
        result = api.get_prochaine_grande_maree()
        assert result is None

    def test_skips_past_tides(self):
        """Test that it ignores tides in the past."""
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._donnees = {
            "horaire_0_0": {
                "coeff": 110,
                "hauteur": 7.0,
                "horaire": "06:30",
                "etat": "PM",
                "nieme": 0,
                "jour": 0,
                "date": "2024-01-15T06:30:00",
                "dateComplete": now - datetime.timedelta(hours=2),
            },
        }
        result = api.get_prochaine_grande_maree()
        assert result is None

    def test_skips_low_tide(self):
        """Test that it ignores BM even with high coef."""
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._donnees = {
            "horaire_0_0": {
                "coeff": 105,
                "hauteur": 1.2,
                "horaire": "12:45",
                "etat": "BM",
                "nieme": 0,
                "jour": 0,
                "date": "2024-01-15T12:45:00",
                "dateComplete": now + datetime.timedelta(hours=4),
            },
        }
        result = api.get_prochaine_grande_maree()
        assert result is None

    def test_returns_first_grande_maree(self):
        """Test that it returns the chronologically first grande marée."""
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._donnees = {
            "horaire_0_0": {
                "coeff": 102,
                "hauteur": 6.5,
                "horaire": "06:30",
                "etat": "PM",
                "nieme": 0,
                "jour": 0,
                "date": "2024-01-15T06:30:00",
                "dateComplete": now + datetime.timedelta(days=3),
            },
            "horaire_1_0": {
                "coeff": 110,
                "hauteur": 7.0,
                "horaire": "18:55",
                "etat": "PM",
                "nieme": 0,
                "jour": 1,
                "date": "2024-01-16T18:55:00",
                "dateComplete": now + datetime.timedelta(days=10),
            },
        }
        result = api.get_prochaine_grande_maree()
        assert result is not None
        assert result["coeff"] == 102

    def test_handles_coef_as_string(self):
        """Test that it handles coef stored as string."""
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._donnees = {
            "horaire_0_0": {
                "coeff": "105",
                "hauteur": 6.8,
                "horaire": "18:55",
                "etat": "PM",
                "nieme": 0,
                "jour": 0,
                "date": "2024-01-16T18:55:00",
                "dateComplete": now + datetime.timedelta(days=1),
            },
        }
        result = api.get_prochaine_grande_maree()
        assert result is not None
        assert result["coeff"] == "105"


class TestRainReliability:
    """Tests for issue #77: probability vs intensity and live-first rain."""

    def test_label_risk_never_returns_tres_forte(self):
        from custom_components.apimareeinfo.apiMareeInfo import _label_risk

        assert _label_risk(100) == "Pluie forte"
        assert _label_risk(76) == "Pluie forte"
        assert _label_risk(50) == "Pluie modérée"
        assert _label_risk(0) == "Temps sec"

    def test_1h_forecast_uses_card_vocabulary(self):
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        start = (now.replace(second=0, microsecond=0) + datetime.timedelta(minutes=10))
        api._donneesPrevisLive = {
            start: {"datetime": start.isoformat(), "precip_risk": 100},
            start + datetime.timedelta(minutes=5): {
                "datetime": (start + datetime.timedelta(minutes=5)).isoformat(),
                "precip_risk": 0,
            },
        }
        _, forecast, source = api.get_1h_forecast()
        assert source == "MeteoConsult Live"
        assert forecast["0 min"] == "Pluie forte"
        assert forecast["5 min"] == "Temps sec"
        assert forecast["60 min"] == "Pas de valeur"
        assert set(forecast.values()) <= {
            "Temps sec",
            "Pluie faible",
            "Pluie modérée",
            "Pluie forte",
            "Pas de valeur",
        }

    def test_1h_forecast_fallback_missing_slot_pas_de_valeur(self):
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        api._donneesPrevis = {
            current_hour: {"precipitation": "2", "dateComplete": current_hour},
        }
        _, forecast, source = api.get_1h_forecast()
        assert "Hourly" in source
        assert forecast["0 min"] == "Pluie modérée"
        assert all(
            value
            in {
                "Temps sec",
                "Pluie faible",
                "Pluie modérée",
                "Pluie forte",
                "Pas de valeur",
            }
            for value in forecast.values()
        )

    def test_rain_chance_none_without_live(self):
        api = ApiMareeInfo()
        api._donneesPrevisLive = {}
        assert api.get_rain_chance() is None

    def test_rain_chance_uses_next_live_slot(self):
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._donneesPrevisLive = {
            now - datetime.timedelta(minutes=5): {
                "datetime": (now - datetime.timedelta(minutes=5)).isoformat(),
                "precip_risk": 90,
            },
            now + datetime.timedelta(minutes=10): {
                "datetime": (now + datetime.timedelta(minutes=10)).isoformat(),
                "precip_risk": 42,
            },
        }
        assert api.get_rain_chance() == 42

    def test_rain_probability_forecast(self):
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        start = now.replace(second=0, microsecond=0) + datetime.timedelta(minutes=5)
        api._donneesPrevisLive = {
            start: {"datetime": start.isoformat(), "precip_risk": 70},
            start + datetime.timedelta(minutes=5): {
                "datetime": (start + datetime.timedelta(minutes=5)).isoformat(),
                "precip_risk": 20,
            },
        }
        probability = api.get_rain_probability_forecast()
        assert probability == {"0 min": 70, "5 min": 20}

    def test_rain_probability_forecast_empty_without_live(self):
        api = ApiMareeInfo()
        api._donneesPrevisLive = {}
        assert api.get_rain_probability_forecast() == {}

    def test_rain_intensity_forecast(self):
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        api._donneesPrevis = {
            current_hour: {"precipitation": "3.5", "dateComplete": current_hour},
        }
        intensity = api.get_rain_intensity_forecast()
        assert intensity["0 min"] == 3.5

    def test_get_next_rain_prefers_live(self):
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        live_dt = now + datetime.timedelta(minutes=20)
        hourly_dt = now + datetime.timedelta(minutes=10)
        api._donneesPrevisLive = {
            live_dt: {"datetime": live_dt.isoformat(), "precip_risk": 80},
        }
        api._donneesPrevis = {
            hourly_dt: {"precipitation": "4", "dateComplete": hourly_dt},
        }
        date, precip = api.get_next_rain()
        assert date == live_dt
        assert precip == 0.0
        assert api._next_rain_source == "live"

    def test_get_next_rain_falls_back_to_hourly(self):
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        live_dt = now + datetime.timedelta(minutes=5)
        hourly_dt = now + datetime.timedelta(minutes=30)
        api._donneesPrevisLive = {
            live_dt: {"datetime": live_dt.isoformat(), "precip_risk": 49},
        }
        api._donneesPrevis = {
            hourly_dt: {"precipitation": "4.5", "dateComplete": hourly_dt},
        }
        date, precip = api.get_next_rain()
        assert date == hourly_dt
        assert precip == 4.5
        assert api._next_rain_source == "hourly"

    def test_get_next_rain_no_rain(self):
        api = ApiMareeInfo()
        now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
        api._donneesPrevisLive = {
            now + datetime.timedelta(minutes=5): {
                "datetime": (now + datetime.timedelta(minutes=5)).isoformat(),
                "precip_risk": 0,
            },
        }
        api._donneesPrevis = {
            now + datetime.timedelta(hours=1): {
                "precipitation": "0",
                "dateComplete": now + datetime.timedelta(hours=1),
            },
        }
        date, precip = api.get_next_rain()
        assert date is None
        assert precip == 0
        assert api._next_rain_source is None

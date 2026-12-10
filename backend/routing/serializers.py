from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from rest_framework import serializers

from .services.geo import haversine_miles
from .services.sampling import MAX_INTERVAL_MILES, MIN_INTERVAL_MILES
from .services.types import LatLon
from .services.tz import timezone_at
from .services.weather import parse_provided

MAX_LOAD_LB = 80_000


def _parsed_weather(value):
    try:
        return parse_provided(value)
    except ValueError as exc:
        raise serializers.ValidationError(str(exc)) from exc
DEPARTURE_PAST_GRACE = timedelta(hours=1)
DEPARTURE_MAX_AHEAD = timedelta(hours=48)


class PlaceSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=200)
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)


class TripPlanSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure_local = serializers.DateTimeField(
        help_text="Wall-clock time at the origin, without offset, e.g. 2026-12-11T06:00"
    )
    load_weight_lb = serializers.IntegerField(min_value=0, max_value=MAX_LOAD_LB)
    interval_miles = serializers.IntegerField(min_value=MIN_INTERVAL_MILES, max_value=MAX_INTERVAL_MILES)
    use_hos = serializers.BooleanField(default=True)
    # Browser-fetched forecasts, sent only after the server answered "weather_needed".
    weather = serializers.ListField(child=serializers.DictField(), required=False, allow_empty=True)

    def validate_weather(self, value):
        return _parsed_weather(value)

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if haversine_miles(LatLon(o["lat"], o["lon"]), LatLon(d["lat"], d["lon"])) < 5:
            raise serializers.ValidationError("Origin and destination must be at least 5 miles apart.")

        tz = ZoneInfo(timezone_at(o["lat"], o["lon"]))
        departure = attrs["departure_local"].replace(tzinfo=None).replace(tzinfo=tz)
        now = datetime.now(UTC)
        if departure < now - DEPARTURE_PAST_GRACE:
            raise serializers.ValidationError({"departure_local": "Departure cannot be in the past."})
        if departure > now + DEPARTURE_MAX_AHEAD:
            raise serializers.ValidationError(
                {"departure_local": "Departure must be within the next 48 hours (forecast window)."}
            )
        attrs["departure"] = departure
        return attrs


class HeatmapSerializer(serializers.Serializer):
    routes = serializers.ListField(
        child=serializers.ListField(
            child=serializers.ListField(child=serializers.FloatField(), min_length=2, max_length=2),
            min_length=2,
            max_length=2000,
        ),
        min_length=1,
        max_length=5,
        help_text="Route polylines as [[lon, lat], ...]",
    )
    start = serializers.DateTimeField()
    load_weight_lb = serializers.IntegerField(min_value=0, max_value=MAX_LOAD_LB)
    weather = serializers.ListField(child=serializers.DictField(), required=False, allow_empty=True)

    def validate_weather(self, value):
        return _parsed_weather(value)

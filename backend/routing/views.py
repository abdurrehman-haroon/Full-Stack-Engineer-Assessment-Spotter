import logging

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .serializers import HeatmapSerializer, TripPlanSerializer
from .services import geocoding
from .services.heatmap import build_heatmap
from .services.http import UpstreamError
from .services.planner import TripRequest, plan_trip
from .services.types import LatLon

logger = logging.getLogger(__name__)


@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})


@api_view(["GET"])
def geocode(request):
    try:
        return Response({"results": geocoding.search(request.query_params.get("q", ""))})
    except UpstreamError as exc:
        logger.warning("Geocoding failed: %s", exc)
        return Response({"detail": "Place search is temporarily unavailable."}, status=502)


@api_view(["POST"])
def plan(request):
    serializer = TripPlanSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    trip = TripRequest(
        origin=LatLon(data["origin"]["lat"], data["origin"]["lon"]),
        origin_label=data["origin"]["label"],
        destination=LatLon(data["destination"]["lat"], data["destination"]["lon"]),
        destination_label=data["destination"]["label"],
        departure=data["departure"],
        load_lb=data["load_weight_lb"],
        interval_miles=int(data["interval_miles"]),
        use_hos=data["use_hos"],
    )
    try:
        return Response(plan_trip(trip))
    except UpstreamError as exc:
        logger.warning("Trip planning failed: %s", exc)
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)


@api_view(["POST"])
def heatmap(request):
    serializer = HeatmapSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    polylines = [[LatLon(lat, lon) for lon, lat in line] for line in data["routes"]]
    try:
        return Response(build_heatmap(polylines, data["start"], data["load_weight_lb"]))
    except UpstreamError as exc:
        logger.warning("Heatmap failed: %s", exc)
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

from django.urls import path

from . import apis

urlpatterns = [
    path(
        "organizations/<int:organization_id>/venues/",
        apis.VenueCreateApi.as_view(),
        name="venue-create",
    ),
    path(
        "venues/<int:venue_id>/seat-maps/",
        apis.SeatMapCreateApi.as_view(),
        name="seat-map-create",
    ),
]

from django.urls import path

from . import apis, availability_apis, catalog_apis, poster_apis

urlpatterns = [
    path("organizations/<int:organization_id>/events/", apis.EventCreateApi.as_view(), name="event-create"),
    path("events/", catalog_apis.CatalogApi.as_view(), name="catalog"),
    path("events/<int:event_id>/", apis.EventDetailApi.as_view(), name="event-detail"),
    path("events/<int:event_id>/ticket-types/", apis.TicketTypeCreateApi.as_view(), name="ticket-type-create"),
    path("events/<int:event_id>/poster/", poster_apis.PosterApi.as_view(), name="event-poster"),
    path("events/<int:event_id>/availability/", availability_apis.AvailabilityApi.as_view(), name="event-availability"),
    path("events/<int:event_id>/cancel/", apis.EventCancelApi.as_view(), name="event-cancel"),
    path("events/<int:event_id>/submit/", apis.EventSubmitApi.as_view(), name="event-submit"),
    path("moderation/events/<int:event_id>/approve/", apis.EventApproveApi.as_view(), name="event-approve"),
    path("moderation/events/<int:event_id>/reject/", apis.EventRejectApi.as_view(), name="event-reject"),
]

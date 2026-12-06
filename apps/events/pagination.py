from rest_framework.pagination import CursorPagination

ORDERINGS = {
    "starts_at": ("starts_at", "id"),
    "-starts_at": ("-starts_at", "-id"),
    "-published_at": ("-published_at", "-id"),
}
ORDERING_CHOICES = list(ORDERINGS)


class CatalogCursorPagination(CursorPagination):
    page_size = 20
    page_size_query_param = "limit"
    max_page_size = 100

    def get_ordering(self, request, queryset, view):
        return ORDERINGS.get(request.query_params.get("ordering") or "starts_at", ORDERINGS["starts_at"])

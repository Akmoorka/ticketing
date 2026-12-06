from django.urls import path

from . import moderation_apis

urlpatterns = [
    path(
        "moderation/organizations/<int:organization_id>/approve/",
        moderation_apis.OrganizationApproveApi.as_view(),
        name="organization-approve",
    ),
    path(
        "moderation/organizations/<int:organization_id>/block/",
        moderation_apis.OrganizationBlockApi.as_view(),
        name="organization-block",
    ),
]

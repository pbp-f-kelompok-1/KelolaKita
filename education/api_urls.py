from django.urls import path

from education.api_views import (
    ArticleDetail,
    ArticleList,
    DistributionList,
    EventDetail,
    EventList,
    PartnerList,
    StaffArticleDetail,
    StaffArticleListCreate,
    StaffDistributionDetail,
    StaffDistributionListCreate,
    StaffEventDetail,
    StaffEventListCreate,
    StaffLocationList,
    StaffStatusView,
)

urlpatterns = [
    path("articles/", ArticleList.as_view(), name="education_api_articles"),
    path("articles/<slug:slug>/", ArticleDetail.as_view(), name="education_api_article"),
    path("events/", EventList.as_view(), name="education_api_events"),
    path("events/<int:pk>/", EventDetail.as_view(), name="education_api_event"),
    path("distributions/", DistributionList.as_view(), name="education_api_distributions"),
    path("partners/", PartnerList.as_view(), name="education_api_partners"),
    path("staff/status/", StaffStatusView.as_view(), name="education_api_staff_status"),
    path("staff/locations/", StaffLocationList.as_view(), name="education_api_staff_locations"),
    path("manage/articles/", StaffArticleListCreate.as_view(), name="education_api_manage_articles"),
    path("manage/articles/<int:pk>/", StaffArticleDetail.as_view(), name="education_api_manage_article"),
    path("manage/events/", StaffEventListCreate.as_view(), name="education_api_manage_events"),
    path("manage/events/<int:pk>/", StaffEventDetail.as_view(), name="education_api_manage_event"),
    path("manage/distributions/", StaffDistributionListCreate.as_view(), name="education_api_manage_distributions"),
    path("manage/distributions/<int:pk>/", StaffDistributionDetail.as_view(), name="education_api_manage_distribution"),
]

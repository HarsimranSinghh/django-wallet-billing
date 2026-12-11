from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from billing.views import BillingView
from consultations.views import (
    AcceptView,
    AssignView,
    EndView,
    SessionCreateView,
    SessionDetailView,
    StartView,
)
from users.views import RegistrationView
from wallets.views import BalanceView, CallbackView, RechargeView

api_patterns = [
    path("auth/register/", RegistrationView.as_view(), name="register"),
    path("auth/token/", TokenObtainPairView.as_view(), name="token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("wallet/", BalanceView.as_view(), name="wallet"),
    path("wallet/recharges/", RechargeView.as_view(), name="recharge"),
    path(
        "internal/recharge-callback/", CallbackView.as_view(), name="recharge-callback"
    ),
    path("consultations/", SessionCreateView.as_view(), name="session-create"),
    path(
        "consultations/<uuid:session_id>/",
        SessionDetailView.as_view(),
        name="session-detail",
    ),
    path(
        "consultations/<uuid:session_id>/assign/",
        AssignView.as_view(),
        name="session-assign",
    ),
    path(
        "consultations/<uuid:session_id>/accept/",
        AcceptView.as_view(),
        name="session-accept",
    ),
    path(
        "consultations/<uuid:session_id>/start/",
        StartView.as_view(),
        name="session-start",
    ),
    path("consultations/<uuid:session_id>/end/", EndView.as_view(), name="session-end"),
    path(
        "internal/consultations/<uuid:session_id>/bill/",
        BillingView.as_view(),
        name="session-bill",
    ),
    path(
        "schema/",
        SpectacularAPIView.as_view(
            authentication_classes=[], permission_classes=[AllowAny]
        ),
        name="schema",
    ),
    path(
        "docs/",
        SpectacularSwaggerView.as_view(
            url_name="schema", authentication_classes=[], permission_classes=[AllowAny]
        ),
        name="swagger",
    ),
]
urlpatterns = [path("api/v1/", include(api_patterns))]

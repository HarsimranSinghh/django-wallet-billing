from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from billing.services import end_session
from consultations.serializers import (
    AssignmentInput,
    EmptyInput,
    SessionInput,
    SessionOutput,
)
from consultations.services import (
    accept_session,
    assign_session,
    create_session,
    get_session,
    start_session,
)
from users.permissions import IsWalletUser


class SessionCreateView(APIView):
    permission_classes = [IsWalletUser]

    @extend_schema(request=SessionInput, responses={201: SessionOutput})
    def post(self, request):
        serializer = SessionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            SessionOutput(
                create_session(request.user, **serializer.validated_data)
            ).data,
            status=201,
        )


class SessionDetailView(APIView):
    @extend_schema(responses=SessionOutput)
    def get(self, request, session_id):
        return Response(SessionOutput(get_session(session_id, request.user)).data)


class SessionActionView(APIView):
    input_serializer = EmptyInput

    def post(self, request, session_id):
        serializer = self.input_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = self.transition(session_id, request.user, **serializer.validated_data)
        return Response(SessionOutput(session).data)


@extend_schema(request=AssignmentInput, responses=SessionOutput)
class AssignView(SessionActionView):
    input_serializer = AssignmentInput
    transition = staticmethod(assign_session)


@extend_schema(request=None, responses=SessionOutput)
class AcceptView(SessionActionView):
    transition = staticmethod(accept_session)


@extend_schema(request=None, responses=SessionOutput)
class StartView(SessionActionView):
    transition = staticmethod(start_session)


@extend_schema(request=None, responses=SessionOutput)
class EndView(SessionActionView):
    transition = staticmethod(end_session)

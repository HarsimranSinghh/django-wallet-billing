from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from billing.services import bill_session
from config.api import BillingAuthentication
from consultations.serializers import EmptyInput, SessionOutput


class BillingOutput(serializers.Serializer):
    session = SessionOutput()
    newly_billed_minutes = serializers.IntegerField()


class BillingView(APIView):
    authentication_classes = [BillingAuthentication]

    @extend_schema(request=None, responses=BillingOutput)
    def post(self, request, session_id):
        serializer = EmptyInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(BillingOutput(bill_session(session_id)).data)

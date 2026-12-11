from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import RechargeAuthentication
from users.permissions import IsWalletUser
from wallets.models import Wallet
from wallets.serializers import (
    BalanceSerializer,
    CallbackInput,
    RechargeInput,
    RechargeOutput,
)
from wallets.services import initiate_recharge, resolve_recharge


class BalanceView(APIView):
    permission_classes = [IsWalletUser]

    @extend_schema(responses=BalanceSerializer)
    def get(self, request):
        wallet = Wallet.objects.get(user=request.user)
        return Response(
            BalanceSerializer({"balance": wallet.balance, "currency": "INR"}).data
        )


class RechargeView(APIView):
    permission_classes = [IsWalletUser]

    @extend_schema(request=RechargeInput, responses={201: RechargeOutput})
    def post(self, request):
        serializer = RechargeInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        recharge = initiate_recharge(request.user, **serializer.validated_data)
        return Response(RechargeOutput(recharge).data, status=201)


class CallbackView(APIView):
    authentication_classes = [RechargeAuthentication]

    @extend_schema(request=CallbackInput, responses=RechargeOutput)
    def post(self, request):
        serializer = CallbackInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        recharge = resolve_recharge(**serializer.validated_data)
        return Response(RechargeOutput(recharge).data)

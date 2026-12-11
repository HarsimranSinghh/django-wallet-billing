import json
import logging
from collections.abc import Mapping
from functools import partial

from django.conf import settings
from django.db import transaction
from django.utils.crypto import constant_time_compare
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    ValidationError,
)
from rest_framework.views import exception_handler as drf_exception_handler


class BusinessError(APIException):
    def __init__(self, code: str, detail: str, status: int = 400):
        self.status_code = status
        super().__init__(detail, code)


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, ValidationError):
        response.data = {
            "code": "validation_error",
            "detail": "Request validation failed.",
            "fields": response.data,
        }
    elif isinstance(response.data, Mapping) and "detail" in response.data:
        detail = response.data["detail"]
        response.data = {
            "code": response.data.get("code", getattr(detail, "code", "request_error")),
            "detail": detail,
            **(
                {"fields": response.data["messages"]}
                if "messages" in response.data
                else {}
            ),
        }
    return response


class StrictInputMixin:
    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown = set(data) - {
                name for name, field in self.fields.items() if not field.read_only
            }
            if unknown:
                raise ValidationError(
                    dict.fromkeys(sorted(unknown), "Unexpected field.")
                )
        return super().to_internal_value(data)


def audit(event: str, **fields) -> None:
    message = json.dumps({"event": event, **fields}, default=str)
    transaction.on_commit(partial(logging.getLogger("wallet_audit").info, message))


class InternalPrincipal:
    is_authenticated = True


class InternalKeyAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return self.header

    def authenticate(self, request):
        expected = getattr(settings, self.setting)
        provided = request.headers.get(self.header, "")
        if not expected or not constant_time_compare(expected, provided):
            raise AuthenticationFailed("Invalid internal credential.")
        return InternalPrincipal(), None


class RechargeAuthentication(InternalKeyAuthentication):
    setting = "RECHARGE_CALLBACK_KEY"
    header = "X-Recharge-Key"


class BillingAuthentication(InternalKeyAuthentication):
    setting = "BILLING_TRIGGER_KEY"
    header = "X-Billing-Key"


class RechargeAuthSchema(OpenApiAuthenticationExtension):
    target_class = RechargeAuthentication
    name = "rechargeKey"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "header", "name": RechargeAuthentication.header}


class BillingAuthSchema(OpenApiAuthenticationExtension):
    target_class = BillingAuthentication
    name = "billingKey"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "header", "name": BillingAuthentication.header}

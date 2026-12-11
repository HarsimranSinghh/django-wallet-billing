from django.contrib.auth.password_validation import validate_password
from django.db import IntegrityError
from rest_framework import generics, serializers
from rest_framework.permissions import AllowAny

from config.api import StrictInputMixin
from users.models import User
from users.services import register_user


class RegistrationSerializer(StrictInputMixin, serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )

    class Meta:
        model = User
        fields = ("id", "username", "password", "role")
        read_only_fields = ("id", "role")

    def validate(self, attrs):
        validate_password(attrs["password"], User(username=attrs["username"]))
        return attrs

    def create(self, validated_data):
        try:
            return register_user(**validated_data)
        except IntegrityError as exc:
            username = User.normalize_username(validated_data["username"])
            if User.objects.filter(username=username).exists():
                raise serializers.ValidationError(
                    {"username": "Username is already in use."}
                ) from exc
            raise


class RegistrationView(generics.CreateAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = RegistrationSerializer

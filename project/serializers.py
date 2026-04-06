from rest_framework import serializers
from django.contrib.auth import authenticate
from .models import User, Category, Transaction, AuditLog


# ---------------------------------------------------------------------------
# Auth serializers
# ---------------------------------------------------------------------------

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        user = authenticate(
            username=data['username'],
            password=data['password'],
        )
        if not user:
            raise serializers.ValidationError("Invalid username or password.")
        if not user.is_active:
            raise serializers.ValidationError("This account has been deactivated.")
        data['user'] = user
        return data


# ---------------------------------------------------------------------------
# User serializers
# ---------------------------------------------------------------------------

class UserSerializer(serializers.ModelSerializer):
    """Read serializer — never exposes password."""

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'role', 'is_active', 'created_at']
        read_only_fields = ['id', 'created_at']


class UserCreateSerializer(serializers.ModelSerializer):
    """Used by admins to create new users."""
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'password', 'role']
        read_only_fields = ['id']

    def create(self, validated_data):
        password = validated_data.pop('password')
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class UserUpdateSerializer(serializers.ModelSerializer):
    """Admins can update role and active status only."""

    class Meta:
        model = User
        fields = ['role', 'is_active']


# ---------------------------------------------------------------------------
# Category serializers
# ---------------------------------------------------------------------------

class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name', 'created_at']
        read_only_fields = ['id', 'created_at']

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Category name cannot be blank.")
        return value


# ---------------------------------------------------------------------------
# Transaction serializers
# ---------------------------------------------------------------------------

class TransactionSerializer(serializers.ModelSerializer):
    """Full read serializer — expands category name for display."""
    category_name = serializers.CharField(
        source='category.name',
        read_only=True,
        default=None,
    )
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = Transaction
        fields = [
            'id', 'username', 'amount', 'type', 'category',
            'category_name', 'date', 'notes', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'username', 'category_name', 'created_at', 'updated_at']


class TransactionCreateSerializer(serializers.ModelSerializer):
    """Write serializer for creating / updating transactions."""

    class Meta:
        model = Transaction
        fields = ['amount', 'type', 'category', 'date', 'notes']

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        return value

    def validate_category(self, category):
        """Ensure the category belongs to the requesting user."""
        request = self.context.get('request')
        if category and request and category.user != request.user:
            raise serializers.ValidationError(
                "You can only use your own categories."
            )
        return category

    def validate(self, data):
        if data.get('type') not in [Transaction.Type.INCOME, Transaction.Type.EXPENSE]:
            raise serializers.ValidationError(
                {"type": "Must be 'income' or 'expense'."}
            )
        return data


# ---------------------------------------------------------------------------
# Summary serializers (output only — no model binding)
# ---------------------------------------------------------------------------

class CategoryBreakdownSerializer(serializers.Serializer):
    category = serializers.CharField()
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
    count = serializers.IntegerField()
    percentage = serializers.FloatField()


class MonthlyTotalSerializer(serializers.Serializer):
    year = serializers.IntegerField()
    month = serializers.IntegerField()
    month_label = serializers.CharField()
    income = serializers.DecimalField(max_digits=12, decimal_places=2)
    expense = serializers.DecimalField(max_digits=12, decimal_places=2)
    net = serializers.DecimalField(max_digits=12, decimal_places=2)


class SummarySerializer(serializers.Serializer):
    total_income = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_expense = serializers.DecimalField(max_digits=12, decimal_places=2)
    balance = serializers.DecimalField(max_digits=12, decimal_places=2)
    transaction_count = serializers.IntegerField()
    income_count = serializers.IntegerField()
    expense_count = serializers.IntegerField()


# ---------------------------------------------------------------------------
# AuditLog serializer
# ---------------------------------------------------------------------------

class AuditLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = AuditLog
        fields = ['id', 'username', 'action', 'target_model', 'target_id', 'detail', 'timestamp']
        read_only_fields = fields
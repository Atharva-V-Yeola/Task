"""
views.py — thin API layer.

Each view does exactly four things:
  1. Check authentication (handled by DRF permission classes)
  2. Parse + validate input via serializers
  3. Delegate to a service function
  4. Return a shaped JSON response

No business logic. No direct ORM queries. No role checks here.
"""

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.authtoken.models import Token
from django.core.exceptions import PermissionDenied, ObjectDoesNotExist

from .models import User, Category
from .permissions import IsViewer, IsAnalyst, IsAdmin
from .serializers import (
    LoginSerializer,
    UserSerializer, UserCreateSerializer, UserUpdateSerializer,
    CategorySerializer,
    TransactionSerializer, TransactionCreateSerializer,
    SummarySerializer, CategoryBreakdownSerializer,
    MonthlyTotalSerializer, AuditLogSerializer,
)
from . import services


def _error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def _handle_service_errors(func):
    """
    Decorator that translates service-layer exceptions into clean HTTP responses.
    Keeps every view free of try/except boilerplate.
    """
    from functools import wraps

    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except PermissionDenied as e:
            return _error(str(e), status.HTTP_403_FORBIDDEN)
        except ObjectDoesNotExist as e:
            return _error(str(e), status.HTTP_404_NOT_FOUND)
        except ValueError as e:
            return _error(str(e), status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return _error(f"Unexpected error: {str(e)}", status.HTTP_500_INTERNAL_SERVER_ERROR)

    return wrapper


# ---------------------------------------------------------------------------
# Auth views
# ---------------------------------------------------------------------------

class LoginView(APIView):
    """
    POST /api/auth/login/
    Public endpoint — no authentication required.
    Returns a token on success.
    """
    permission_classes = []

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.validated_data['user']
        token, _ = Token.objects.get_or_create(user=user)

        return Response({
            'token': token.key,
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'role': user.role,
            }
        }, status=status.HTTP_200_OK)


class LogoutView(APIView):
    """
    POST /api/auth/logout/
    Deletes the user's token, invalidating future requests.
    """
    permission_classes = [IsViewer]

    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response({'message': 'Logged out successfully.'}, status=status.HTTP_200_OK)


class MeView(APIView):
    """GET /api/auth/me/ — returns the current user's profile."""
    permission_classes = [IsViewer]

    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data)


# ---------------------------------------------------------------------------
# Category views
# ---------------------------------------------------------------------------

class CategoryListCreateView(APIView):
    """
    GET  /api/categories/  — list this user's categories (all roles)
    POST /api/categories/  — create a new category (admin only)
    """
    permission_classes = [IsViewer]

    def get(self, request):
        categories = services.get_user_categories(request.user)
        serializer = CategorySerializer(categories, many=True)
        return Response(serializer.data)

    @_handle_service_errors
    def post(self, request):
        serializer = CategorySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        category = services.create_category(request.user, serializer.validated_data['name'])
        return Response(CategorySerializer(category).data, status=status.HTTP_201_CREATED)


class CategoryDeleteView(APIView):
    """DELETE /api/categories/<id>/ — admin only."""
    permission_classes = [IsAdmin]

    @_handle_service_errors
    def delete(self, request, pk):
        services.delete_category(request.user, pk)
        return Response({'message': 'Category deleted.'}, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Transaction views
# ---------------------------------------------------------------------------

class TransactionListCreateView(APIView):
    """
    GET  /api/transactions/  — list transactions with optional filters (all roles)
    POST /api/transactions/  — create a transaction (admin only)

    Query params for GET:
        type, category_id, date_from, date_to, search
    """
    permission_classes = [IsViewer]

    @_handle_service_errors
    def get(self, request):
        # Analysts and admins can filter; viewers get plain list
        filters = {}
        if request.user.has_min_role(User.Role.ANALYST):
            filters = {
                'type': request.query_params.get('type'),
                'category_id': request.query_params.get('category_id'),
                'date_from': request.query_params.get('date_from'),
                'date_to': request.query_params.get('date_to'),
                'search': request.query_params.get('search'),
            }
            # Remove None values so service doesn't apply empty filters
            filters = {k: v for k, v in filters.items() if v}

        transactions = services.get_transactions(request.user, filters)

        # Manual pagination to keep it dependency-light
        page = int(request.query_params.get('page', 1))
        page_size = 20
        start = (page - 1) * page_size
        end = start + page_size
        total = transactions.count()

        serializer = TransactionSerializer(transactions[start:end], many=True)
        return Response({
            'count': total,
            'page': page,
            'total_pages': max(1, -(-total // page_size)),  # ceiling division
            'results': serializer.data,
        })

    @_handle_service_errors
    def post(self, request):
        serializer = TransactionCreateSerializer(
            data=request.data, context={'request': request}
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        transaction = services.create_transaction(request.user, serializer.validated_data)
        return Response(
            TransactionSerializer(transaction).data,
            status=status.HTTP_201_CREATED,
        )


class TransactionDetailView(APIView):
    """
    GET    /api/transactions/<id>/  — retrieve (all roles, own data)
    PUT    /api/transactions/<id>/  — update (admin only)
    DELETE /api/transactions/<id>/  — delete (admin only)
    """
    permission_classes = [IsViewer]

    @_handle_service_errors
    def get(self, request, pk):
        transaction = services.get_transaction_by_id(request.user, pk)
        return Response(TransactionSerializer(transaction).data)

    @_handle_service_errors
    def put(self, request, pk):
        serializer = TransactionCreateSerializer(
            data=request.data, context={'request': request}, partial=True
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        transaction = services.update_transaction(request.user, pk, serializer.validated_data)
        return Response(TransactionSerializer(transaction).data)

    @_handle_service_errors
    def delete(self, request, pk):
        services.delete_transaction(request.user, pk)
        return Response({'message': 'Transaction deleted.'}, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Summary / analytics views
# ---------------------------------------------------------------------------

class SummaryView(APIView):
    """GET /api/summary/ — top-level totals (all roles)."""
    permission_classes = [IsViewer]

    @_handle_service_errors
    def get(self, request):
        data = services.get_summary(request.user)
        return Response(SummarySerializer(data).data)


class CategoryBreakdownView(APIView):
    """
    GET /api/summary/categories/  — breakdown per category (analyst+)
    Query params: type=income|expense
    """
    permission_classes = [IsAnalyst]

    @_handle_service_errors
    def get(self, request):
        transaction_type = request.query_params.get('type')
        data = services.get_category_breakdown(request.user, transaction_type)
        return Response(CategoryBreakdownSerializer(data, many=True).data)


class MonthlyTotalsView(APIView):
    """
    GET /api/summary/monthly/  — month-by-month breakdown (analyst+)
    Query params: year=2024
    """
    permission_classes = [IsAnalyst]

    @_handle_service_errors
    def get(self, request):
        year = request.query_params.get('year')
        if year:
            try:
                year = int(year)
            except ValueError:
                return _error("'year' must be a 4-digit integer.")
        data = services.get_monthly_totals(request.user, year)
        return Response(MonthlyTotalSerializer(data, many=True).data)


class RecentActivityView(APIView):
    """GET /api/summary/recent/ — last 10 transactions (all roles)."""
    permission_classes = [IsViewer]

    @_handle_service_errors
    def get(self, request):
        transactions = services.get_recent_activity(request.user)
        return Response(TransactionSerializer(transactions, many=True).data)


# ---------------------------------------------------------------------------
# User management views (admin only)
# ---------------------------------------------------------------------------

class UserListCreateView(APIView):
    """
    GET  /api/users/  — list all users
    POST /api/users/  — create a new user
    Both admin only.
    """
    permission_classes = [IsAdmin]

    @_handle_service_errors
    def get(self, request):
        users = services.list_users(request.user)
        return Response(UserSerializer(users, many=True).data)

    @_handle_service_errors
    def post(self, request):
        serializer = UserCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        user = services.create_user(request.user, serializer.validated_data)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    """
    GET   /api/users/<id>/  — get user details
    PUT   /api/users/<id>/  — update role / active status
    Both admin only.
    """
    permission_classes = [IsAdmin]

    @_handle_service_errors
    def get(self, request, pk):
        users = services.list_users(request.user)
        try:
            user = users.get(id=pk)
        except User.DoesNotExist:
            return _error("User not found.", status.HTTP_404_NOT_FOUND)
        return Response(UserSerializer(user).data)

    @_handle_service_errors
    def put(self, request, pk):
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        user = services.update_user(request.user, pk, serializer.validated_data)
        return Response(UserSerializer(user).data)


# ---------------------------------------------------------------------------
# Audit log view (admin only)
# ---------------------------------------------------------------------------

class AuditLogView(APIView):
    """GET /api/audit/ — view all audit logs (admin only)."""
    permission_classes = [IsAdmin]

    @_handle_service_errors
    def get(self, request):
        logs = services.get_audit_logs(request.user)
        return Response(AuditLogSerializer(logs, many=True).data)
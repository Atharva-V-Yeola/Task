"""
services.py — all business logic lives here.

Views call these functions. No HTTP objects, no serializers.
Just Python objects in, Python objects out. Fully unit-testable.
"""

from decimal import Decimal
from django.db.models import Sum, Count, Q
from django.db.models.functions import TruncMonth
from django.core.exceptions import PermissionDenied, ObjectDoesNotExist
from django.utils import timezone
from calendar import month_abbr

from .models import User, Category, Transaction, AuditLog


# ---------------------------------------------------------------------------
# Permission helpers
# ---------------------------------------------------------------------------

def require_role(user, required_role):
    """
    Raise PermissionDenied if user does not meet the minimum role.
    Call this at the top of any service function that needs access control.
    """
    if not user.has_min_role(required_role):
        raise PermissionDenied(
            f"This action requires the '{required_role}' role. "
            f"Your current role is '{user.role}'."
        )


# ---------------------------------------------------------------------------
# Category services
# ---------------------------------------------------------------------------

DEFAULT_CATEGORIES = [
    'Salary', 'Freelance', 'Investment', 'Business',
    'Food', 'Rent', 'Transport', 'Health',
    'Shopping', 'Entertainment', 'Utilities', 'Education', 'Other',
]


def seed_default_categories(user):
    """Create default categories for a newly registered user."""
    categories = [
        Category(name=name, user=user)
        for name in DEFAULT_CATEGORIES
    ]
    Category.objects.bulk_create(categories, ignore_conflicts=True)


def get_user_categories(user):
    """Return all categories belonging to the user."""
    return Category.objects.filter(user=user)


def create_category(user, name):
    """Create a new custom category for the user."""
    require_role(user, User.Role.ADMIN)
    name = name.strip()
    if Category.objects.filter(user=user, name__iexact=name).exists():
        raise ValueError(f"Category '{name}' already exists.")
    return Category.objects.create(user=user, name=name)


def delete_category(user, category_id):
    """Delete a category. Transactions referencing it become uncategorised."""
    require_role(user, User.Role.ADMIN)
    try:
        category = Category.objects.get(id=category_id, user=user)
    except Category.DoesNotExist:
        raise ObjectDoesNotExist("Category not found.")
    category.delete()


# ---------------------------------------------------------------------------
# Transaction services
# ---------------------------------------------------------------------------

def get_transactions(user, filters=None):
    """
    Return transactions visible to this user.
    - Admins see all transactions.
    - Others see only their own.

    filters (dict, optional):
        type        — 'income' or 'expense'
        category_id — int
        date_from   — date string YYYY-MM-DD
        date_to     — date string YYYY-MM-DD
        search      — string matched against notes
    """
    if user.has_min_role(User.Role.ADMIN):
        qs = Transaction.objects.select_related('user', 'category').all()
    else:
        qs = Transaction.objects.select_related('user', 'category').filter(user=user)

    if filters:
        if filters.get('type'):
            qs = qs.filter(type=filters['type'])

        if filters.get('category_id'):
            qs = qs.filter(category_id=filters['category_id'])

        if filters.get('date_from'):
            qs = qs.filter(date__gte=filters['date_from'])

        if filters.get('date_to'):
            qs = qs.filter(date__lte=filters['date_to'])

        if filters.get('search'):
            qs = qs.filter(notes__icontains=filters['search'])

    return qs


def get_transaction_by_id(user, transaction_id):
    """Fetch a single transaction, enforcing ownership."""
    try:
        if user.has_min_role(User.Role.ADMIN):
            return Transaction.objects.select_related('user', 'category').get(id=transaction_id)
        return Transaction.objects.select_related('user', 'category').get(
            id=transaction_id, user=user
        )
    except Transaction.DoesNotExist:
        raise ObjectDoesNotExist("Transaction not found.")


def create_transaction(user, data):
    """
    Create a new transaction. Admin only.
    data: dict with keys amount, type, category (obj or None), date, notes
    """
    require_role(user, User.Role.ADMIN)
    transaction = Transaction.objects.create(
        user=user,
        amount=data['amount'],
        type=data['type'],
        category=data.get('category'),
        date=data['date'],
        notes=data.get('notes', ''),
    )
    _log_audit(user, AuditLog.Action.CREATE, 'Transaction', transaction.id,
               f"Created {transaction.type} of {transaction.amount}")
    return transaction


def update_transaction(user, transaction_id, data):
    """Update an existing transaction. Admin only."""
    require_role(user, User.Role.ADMIN)
    transaction = get_transaction_by_id(user, transaction_id)

    for field in ('amount', 'type', 'category', 'date', 'notes'):
        if field in data:
            setattr(transaction, field, data[field])

    transaction.save()
    _log_audit(user, AuditLog.Action.UPDATE, 'Transaction', transaction.id,
               f"Updated transaction #{transaction_id}")
    return transaction


def delete_transaction(user, transaction_id):
    """Delete a transaction. Admin only."""
    require_role(user, User.Role.ADMIN)
    transaction = get_transaction_by_id(user, transaction_id)
    detail = f"Deleted {transaction.type} of {transaction.amount} on {transaction.date}"
    transaction.delete()
    _log_audit(user, AuditLog.Action.DELETE, 'Transaction', transaction_id, detail)


# ---------------------------------------------------------------------------
# Summary / analytics services
# ---------------------------------------------------------------------------

def get_summary(user):
    """
    Return top-level financial totals.
    Admins see aggregate across all users; others see their own data.
    """
    qs = _get_base_qs(user)

    aggregates = qs.aggregate(
        total_income=Sum('amount', filter=Q(type=Transaction.Type.INCOME)),
        total_expense=Sum('amount', filter=Q(type=Transaction.Type.EXPENSE)),
        transaction_count=Count('id'),
        income_count=Count('id', filter=Q(type=Transaction.Type.INCOME)),
        expense_count=Count('id', filter=Q(type=Transaction.Type.EXPENSE)),
    )

    total_income = aggregates['total_income'] or Decimal('0.00')
    total_expense = aggregates['total_expense'] or Decimal('0.00')

    return {
        'total_income': total_income,
        'total_expense': total_expense,
        'balance': total_income - total_expense,
        'transaction_count': aggregates['transaction_count'],
        'income_count': aggregates['income_count'],
        'expense_count': aggregates['expense_count'],
    }


def get_category_breakdown(user, transaction_type=None):
    """
    Return a per-category spending/income breakdown.
    Analyst role minimum required.
    """
    require_role(user, User.Role.ANALYST)
    qs = _get_base_qs(user)

    if transaction_type:
        qs = qs.filter(type=transaction_type)

    total = qs.aggregate(grand_total=Sum('amount'))['grand_total'] or Decimal('1.00')

    rows = (
        qs.values('category__name')
        .annotate(total=Sum('amount'), count=Count('id'))
        .order_by('-total')
    )

    result = []
    for row in rows:
        cat_name = row['category__name'] or 'Uncategorised'
        result.append({
            'category': cat_name,
            'total': row['total'],
            'count': row['count'],
            'percentage': round(float(row['total'] / total) * 100, 2),
        })
    return result


def get_monthly_totals(user, year=None):
    """
    Return month-by-month income vs expense breakdown.
    Analyst role minimum required.
    """
    require_role(user, User.Role.ANALYST)
    qs = _get_base_qs(user)

    if year:
        qs = qs.filter(date__year=year)

    rows = (
        qs.annotate(month=TruncMonth('date'))
        .values('month')
        .annotate(
            income=Sum('amount', filter=Q(type=Transaction.Type.INCOME)),
            expense=Sum('amount', filter=Q(type=Transaction.Type.EXPENSE)),
        )
        .order_by('month')
    )

    result = []
    for row in rows:
        income = row['income'] or Decimal('0.00')
        expense = row['expense'] or Decimal('0.00')
        result.append({
            'year': row['month'].year,
            'month': row['month'].month,
            'month_label': month_abbr[row['month'].month],
            'income': income,
            'expense': expense,
            'net': income - expense,
        })
    return result


def get_recent_activity(user, limit=10):
    """Return the most recent N transactions."""
    return _get_base_qs(user).order_by('-created_at')[:limit]


# ---------------------------------------------------------------------------
# User management services (admin only)
# ---------------------------------------------------------------------------

def list_users(requesting_user):
    require_role(requesting_user, User.Role.ADMIN)
    return User.objects.all()


def create_user(requesting_user, data):
    """Admin creates a new user with a given role."""
    require_role(requesting_user, User.Role.ADMIN)
    if User.objects.filter(username=data['username']).exists():
        raise ValueError(f"Username '{data['username']}' is already taken.")
    user = User(
        username=data['username'],
        email=data.get('email', ''),
        role=data.get('role', User.Role.VIEWER),
    )
    user.set_password(data['password'])
    user.save()
    seed_default_categories(user)
    return user


def update_user(requesting_user, target_user_id, data):
    """Admin updates a user's role or active status."""
    require_role(requesting_user, User.Role.ADMIN)
    try:
        target = User.objects.get(id=target_user_id)
    except User.DoesNotExist:
        raise ObjectDoesNotExist("User not found.")

    if 'role' in data:
        target.role = data['role']
    if 'is_active' in data:
        target.is_active = data['is_active']

    target.save()
    return target


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

def get_audit_logs(requesting_user):
    require_role(requesting_user, User.Role.ADMIN)
    return AuditLog.objects.select_related('user').all()


def _log_audit(user, action, model_name, object_id, detail=''):
    """Internal helper — creates an audit log entry silently."""
    AuditLog.objects.create(
        user=user,
        action=action,
        target_model=model_name,
        target_id=object_id,
        detail=detail,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_base_qs(user):
    """Return the base queryset scoped to the user's access level."""
    if user.has_min_role(User.Role.ADMIN):
        return Transaction.objects.select_related('user', 'category').all()
    return Transaction.objects.select_related('user', 'category').filter(user=user)
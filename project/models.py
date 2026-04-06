from django.contrib.auth.models import AbstractUser
from django.db import models
from django.core.validators import MinValueValidator
from decimal import Decimal


class User(AbstractUser):
    """
    Custom user model extending Django's AbstractUser.
    Adds a 'role' field to drive all access control decisions.
    """

    class Role(models.TextChoices):
        VIEWER = 'viewer', 'Viewer'
        ANALYST = 'analyst', 'Analyst'
        ADMIN = 'admin', 'Admin'

    role = models.CharField(
        max_length=10,
        choices=Role.choices,
        default=Role.VIEWER,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.username} ({self.role})"

    @property
    def is_viewer(self):
        return self.role == self.Role.VIEWER

    @property
    def is_analyst(self):
        return self.role == self.Role.ANALYST

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN

    def has_min_role(self, required_role):
        """Check if user meets the minimum role requirement."""
        hierarchy = {
            User.Role.VIEWER: 1,
            User.Role.ANALYST: 2,
            User.Role.ADMIN: 3,
        }
        return hierarchy.get(self.role, 0) >= hierarchy.get(required_role, 0)


class Category(models.Model):
    """
    Transaction categories — owned per user so each user has their own set.
    Seeded with common defaults (salary, food, rent, etc.) on user creation.
    """
    name = models.CharField(max_length=100)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='categories',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        unique_together = ('name', 'user')

    def __str__(self):
        return f"{self.name} ({self.user.username})"


class Transaction(models.Model):
    """
    Core financial record. Each transaction belongs to a user and
    optionally a category. Amount is always positive — 'type' determines
    whether it is income or expense.
    """

    class Type(models.TextChoices):
        INCOME = 'income', 'Income'
        EXPENSE = 'expense', 'Expense'

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='transactions',
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    type = models.CharField(
        max_length=10,
        choices=Type.choices,
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transactions',
    )
    date = models.DateField()
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"{self.type} ₹{self.amount} on {self.date} ({self.user.username})"


class AuditLog(models.Model):
    """
    Tracks create / update / delete actions on transactions.
    Provides accountability — who changed what and when.
    """

    class Action(models.TextChoices):
        CREATE = 'create', 'Create'
        UPDATE = 'update', 'Update'
        DELETE = 'delete', 'Delete'

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name='audit_logs',
    )
    action = models.CharField(max_length=10, choices=Action.choices)
    target_model = models.CharField(max_length=50)
    target_id = models.PositiveIntegerField()
    detail = models.TextField(blank=True, default='')
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.user} {self.action} {self.target_model}#{self.target_id}"
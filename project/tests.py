"""
tests.py — unit and integration tests for the finance tracker.

Run with:  python manage.py test project
Coverage:
  - Models (field validation, role helpers)
  - Services (business logic, permission enforcement)
  - API views (status codes, auth, role-gating, CRUD)
"""

from decimal import Decimal
from datetime import date

from django.test import TestCase
from django.core.exceptions import PermissionDenied, ObjectDoesNotExist
from rest_framework.test import APIClient
from rest_framework import status
from rest_framework.authtoken.models import Token

from .models import User, Category, Transaction, AuditLog
from . import services


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_user(username, role=User.Role.VIEWER, password='testpass123'):
    user = User.objects.create_user(username=username, password=password, role=role)
    services.seed_default_categories(user)
    return user


def make_transaction(user, amount='1000.00', t_type=Transaction.Type.INCOME,
                     txn_date=None, notes=''):
    category = Category.objects.filter(user=user).first()
    return Transaction.objects.create(
        user=user,
        amount=Decimal(amount),
        type=t_type,
        category=category,
        date=txn_date or date.today(),
        notes=notes,
    )


def auth_client(user):
    """Return an APIClient pre-authenticated with a token for the given user."""
    client = APIClient()
    token, _ = Token.objects.get_or_create(user=user)
    client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
    return client


# ===========================================================================
# Model tests
# ===========================================================================

class UserModelTest(TestCase):

    def test_role_defaults_to_viewer(self):
        user = User.objects.create_user(username='u1', password='pass')
        self.assertEqual(user.role, User.Role.VIEWER)

    def test_role_properties(self):
        viewer = make_user('v', User.Role.VIEWER)
        analyst = make_user('a', User.Role.ANALYST)
        admin = make_user('ad', User.Role.ADMIN)

        self.assertTrue(viewer.is_viewer)
        self.assertFalse(viewer.is_analyst)
        self.assertTrue(analyst.is_analyst)
        self.assertFalse(analyst.is_admin)
        self.assertTrue(admin.is_admin)

    def test_has_min_role_hierarchy(self):
        viewer = make_user('v2', User.Role.VIEWER)
        analyst = make_user('a2', User.Role.ANALYST)
        admin = make_user('ad2', User.Role.ADMIN)

        # viewer meets viewer but not analyst or admin
        self.assertTrue(viewer.has_min_role(User.Role.VIEWER))
        self.assertFalse(viewer.has_min_role(User.Role.ANALYST))
        self.assertFalse(viewer.has_min_role(User.Role.ADMIN))

        # analyst meets viewer and analyst but not admin
        self.assertTrue(analyst.has_min_role(User.Role.VIEWER))
        self.assertTrue(analyst.has_min_role(User.Role.ANALYST))
        self.assertFalse(analyst.has_min_role(User.Role.ADMIN))

        # admin meets all
        self.assertTrue(admin.has_min_role(User.Role.VIEWER))
        self.assertTrue(admin.has_min_role(User.Role.ANALYST))
        self.assertTrue(admin.has_min_role(User.Role.ADMIN))

    def test_str_representation(self):
        user = make_user('testuser', User.Role.ADMIN)
        self.assertIn('testuser', str(user))
        self.assertIn('admin', str(user))


class TransactionModelTest(TestCase):

    def setUp(self):
        self.user = make_user('txnuser', User.Role.ADMIN)

    def test_create_income_transaction(self):
        txn = make_transaction(self.user, '5000.00', Transaction.Type.INCOME)
        self.assertEqual(txn.amount, Decimal('5000.00'))
        self.assertEqual(txn.type, Transaction.Type.INCOME)
        self.assertEqual(txn.user, self.user)

    def test_create_expense_transaction(self):
        txn = make_transaction(self.user, '250.50', Transaction.Type.EXPENSE)
        self.assertEqual(txn.type, Transaction.Type.EXPENSE)

    def test_str_representation(self):
        txn = make_transaction(self.user, '100.00')
        self.assertIn('100', str(txn))


class CategoryModelTest(TestCase):

    def test_seed_creates_default_categories(self):
        user = make_user('catuser', User.Role.ADMIN)
        count = Category.objects.filter(user=user).count()
        self.assertGreater(count, 0)

    def test_category_unique_per_user(self):
        user = make_user('catuser2', User.Role.ADMIN)
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            Category.objects.create(user=user, name='Salary')
            Category.objects.create(user=user, name='Salary')

    def test_same_category_name_for_different_users(self):
        user1 = make_user('cu1', User.Role.ADMIN)
        user2 = make_user('cu2', User.Role.ADMIN)
        # Should not raise
        Category.objects.get_or_create(user=user1, name='UniqueShared')
        Category.objects.get_or_create(user=user2, name='UniqueShared')
        self.assertEqual(Category.objects.filter(name='UniqueShared').count(), 2)


# ===========================================================================
# Service tests
# ===========================================================================

class PermissionServiceTest(TestCase):

    def test_require_role_raises_for_insufficient_role(self):
        viewer = make_user('pv', User.Role.VIEWER)
        with self.assertRaises(PermissionDenied):
            services.require_role(viewer, User.Role.ADMIN)

    def test_require_role_passes_for_sufficient_role(self):
        admin = make_user('pa', User.Role.ADMIN)
        # Should not raise
        services.require_role(admin, User.Role.ADMIN)
        services.require_role(admin, User.Role.ANALYST)
        services.require_role(admin, User.Role.VIEWER)


class TransactionServiceTest(TestCase):

    def setUp(self):
        self.admin = make_user('svc_admin', User.Role.ADMIN)
        self.viewer = make_user('svc_viewer', User.Role.VIEWER)
        self.analyst = make_user('svc_analyst', User.Role.ANALYST)

        # Seed some transactions
        for i in range(3):
            make_transaction(self.admin, f'{(i+1)*1000}.00', Transaction.Type.INCOME)
        for i in range(2):
            make_transaction(self.admin, f'{(i+1)*500}.00', Transaction.Type.EXPENSE)

    def test_admin_can_create_transaction(self):
        category = Category.objects.filter(user=self.admin).first()
        data = {
            'amount': Decimal('3000.00'),
            'type': Transaction.Type.INCOME,
            'category': category,
            'date': date.today(),
            'notes': 'Test income',
        }
        txn = services.create_transaction(self.admin, data)
        self.assertEqual(txn.amount, Decimal('3000.00'))
        self.assertEqual(txn.user, self.admin)

    def test_viewer_cannot_create_transaction(self):
        category = Category.objects.filter(user=self.viewer).first()
        data = {
            'amount': Decimal('100.00'),
            'type': Transaction.Type.INCOME,
            'category': category,
            'date': date.today(),
            'notes': '',
        }
        with self.assertRaises(PermissionDenied):
            services.create_transaction(self.viewer, data)

    def test_analyst_cannot_create_transaction(self):
        category = Category.objects.filter(user=self.analyst).first()
        data = {
            'amount': Decimal('100.00'),
            'type': Transaction.Type.EXPENSE,
            'category': category,
            'date': date.today(),
            'notes': '',
        }
        with self.assertRaises(PermissionDenied):
            services.create_transaction(self.analyst, data)

    def test_get_transactions_viewer_sees_own_only(self):
        make_transaction(self.viewer, '200.00')
        txns = services.get_transactions(self.viewer)
        for t in txns:
            self.assertEqual(t.user, self.viewer)

    def test_get_transactions_admin_sees_all(self):
        make_transaction(self.viewer, '200.00')
        txns = services.get_transactions(self.admin)
        users = set(t.user_id for t in txns)
        self.assertGreater(len(users), 0)

    def test_filter_by_type(self):
        txns = services.get_transactions(self.admin, filters={'type': 'income'})
        for t in txns:
            self.assertEqual(t.type, Transaction.Type.INCOME)

    def test_filter_by_date_range(self):
        today = date.today()
        txns = services.get_transactions(self.admin, filters={
            'date_from': str(today),
            'date_to': str(today),
        })
        for t in txns:
            self.assertEqual(t.date, today)

    def test_admin_can_delete_transaction(self):
        txn = make_transaction(self.admin, '999.00')
        txn_id = txn.id
        services.delete_transaction(self.admin, txn_id)
        self.assertFalse(Transaction.objects.filter(id=txn_id).exists())

    def test_viewer_cannot_delete_transaction(self):
        txn = make_transaction(self.admin, '999.00')
        with self.assertRaises(PermissionDenied):
            services.delete_transaction(self.viewer, txn.id)

    def test_delete_creates_audit_log(self):
        txn = make_transaction(self.admin, '500.00')
        txn_id = txn.id
        services.delete_transaction(self.admin, txn_id)
        log = AuditLog.objects.filter(
            action=AuditLog.Action.DELETE, target_id=txn_id
        ).first()
        self.assertIsNotNone(log)

    def test_get_nonexistent_transaction_raises(self):
        with self.assertRaises(ObjectDoesNotExist):
            services.get_transaction_by_id(self.admin, 999999)

    def test_update_transaction(self):
        txn = make_transaction(self.admin, '1000.00')
        updated = services.update_transaction(self.admin, txn.id, {'notes': 'updated note'})
        self.assertEqual(updated.notes, 'updated note')


class SummaryServiceTest(TestCase):

    def setUp(self):
        self.admin = make_user('sum_admin', User.Role.ADMIN)
        self.analyst = make_user('sum_analyst', User.Role.ANALYST)
        self.viewer = make_user('sum_viewer', User.Role.VIEWER)

        make_transaction(self.admin, '10000.00', Transaction.Type.INCOME)
        make_transaction(self.admin, '10000.00', Transaction.Type.INCOME)
        make_transaction(self.admin, '3000.00', Transaction.Type.EXPENSE)

    def test_summary_totals_are_correct(self):
        summary = services.get_summary(self.admin)
        self.assertEqual(summary['total_income'], Decimal('20000.00'))
        self.assertEqual(summary['total_expense'], Decimal('3000.00'))
        self.assertEqual(summary['balance'], Decimal('17000.00'))
        self.assertEqual(summary['transaction_count'], 3)

    def test_viewer_sees_own_summary(self):
        # viewer has no transactions, balance should be zero
        summary = services.get_summary(self.viewer)
        self.assertEqual(summary['balance'], Decimal('0.00'))

    def test_category_breakdown_requires_analyst(self):
        with self.assertRaises(PermissionDenied):
            services.get_category_breakdown(self.viewer)

    def test_category_breakdown_works_for_analyst(self):
        # analyst sees their own data (none seeded, should return empty list)
        result = services.get_category_breakdown(self.analyst)
        self.assertIsInstance(result, list)

    def test_monthly_totals_requires_analyst(self):
        with self.assertRaises(PermissionDenied):
            services.get_monthly_totals(self.viewer)

    def test_monthly_totals_returns_list(self):
        result = services.get_monthly_totals(self.analyst)
        self.assertIsInstance(result, list)

    def test_monthly_totals_net_is_income_minus_expense(self):
        result = services.get_monthly_totals(self.admin)
        for row in result:
            expected_net = row['income'] - row['expense']
            self.assertEqual(row['net'], expected_net)


class UserServiceTest(TestCase):

    def setUp(self):
        self.admin = make_user('usr_admin', User.Role.ADMIN)
        self.viewer = make_user('usr_viewer', User.Role.VIEWER)

    def test_viewer_cannot_list_users(self):
        with self.assertRaises(PermissionDenied):
            services.list_users(self.viewer)

    def test_admin_can_list_users(self):
        users = services.list_users(self.admin)
        self.assertGreaterEqual(users.count(), 2)

    def test_admin_can_create_user(self):
        new_user = services.create_user(self.admin, {
            'username': 'new_test_user',
            'password': 'securepass123',
            'email': 'new@test.com',
            'role': User.Role.VIEWER,
        })
        self.assertEqual(new_user.username, 'new_test_user')
        self.assertEqual(new_user.role, User.Role.VIEWER)

    def test_duplicate_username_raises_value_error(self):
        with self.assertRaises(ValueError):
            services.create_user(self.admin, {
                'username': 'usr_viewer',  # already exists
                'password': 'pass',
                'role': User.Role.VIEWER,
            })

    def test_admin_can_update_user_role(self):
        updated = services.update_user(self.admin, self.viewer.id, {'role': User.Role.ANALYST})
        self.assertEqual(updated.role, User.Role.ANALYST)

    def test_update_nonexistent_user_raises(self):
        with self.assertRaises(ObjectDoesNotExist):
            services.update_user(self.admin, 999999, {'role': User.Role.ANALYST})


# ===========================================================================
# API view tests
# ===========================================================================

class AuthViewTest(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user = make_user('auth_user', User.Role.ADMIN)

    def test_login_with_valid_credentials(self):
        res = self.client.post('/api/auth/login/', {
            'username': 'auth_user', 'password': 'testpass123'
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('token', res.data)
        self.assertEqual(res.data['user']['role'], 'admin')

    def test_login_with_invalid_credentials(self):
        res = self.client.post('/api/auth/login/', {
            'username': 'auth_user', 'password': 'wrongpassword'
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_me_returns_current_user(self):
        client = auth_client(self.user)
        res = client.get('/api/auth/me/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['username'], 'auth_user')

    def test_me_requires_authentication(self):
        res = self.client.get('/api/auth/me/')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_invalidates_token(self):
        client = auth_client(self.user)
        res = client.post('/api/auth/logout/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # Token should be gone
        self.assertFalse(Token.objects.filter(user=self.user).exists())


class TransactionAPITest(TestCase):

    def setUp(self):
        self.admin = make_user('api_admin', User.Role.ADMIN)
        self.analyst = make_user('api_analyst', User.Role.ANALYST)
        self.viewer = make_user('api_viewer', User.Role.VIEWER)
        self.admin_client = auth_client(self.admin)
        self.analyst_client = auth_client(self.analyst)
        self.viewer_client = auth_client(self.viewer)

        self.category = Category.objects.filter(user=self.admin).first()
        self.txn = make_transaction(self.admin, '5000.00', Transaction.Type.INCOME)

    def test_viewer_can_list_transactions(self):
        res = self.viewer_client.get('/api/transactions/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_list_returns_paginated_structure(self):
        res = self.admin_client.get('/api/transactions/')
        self.assertIn('count', res.data)
        self.assertIn('results', res.data)
        self.assertIn('total_pages', res.data)

    def test_admin_can_create_transaction(self):
        res = self.admin_client.post('/api/transactions/', {
            'amount': '2500.00',
            'type': 'expense',
            'category': self.category.id,
            'date': '2024-03-15',
            'notes': 'Rent payment',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['notes'], 'Rent payment')

    def test_viewer_cannot_create_transaction(self):
        viewer_cat = Category.objects.filter(user=self.viewer).first()
        res = self.viewer_client.post('/api/transactions/', {
            'amount': '100.00',
            'type': 'income',
            'category': viewer_cat.id,
            'date': '2024-03-15',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_analyst_cannot_create_transaction(self):
        analyst_cat = Category.objects.filter(user=self.analyst).first()
        res = self.analyst_client.post('/api/transactions/', {
            'amount': '100.00',
            'type': 'income',
            'category': analyst_cat.id,
            'date': '2024-03-15',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_retrieve_transaction_by_id(self):
        res = self.admin_client.get(f'/api/transactions/{self.txn.id}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(res.data['amount']), Decimal('5000.00'))

    def test_viewer_cannot_see_others_transactions(self):
        res = self.viewer_client.get(f'/api/transactions/{self.txn.id}/')
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_admin_can_update_transaction(self):
        res = self.admin_client.put(f'/api/transactions/{self.txn.id}/', {
            'notes': 'Updated note',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['notes'], 'Updated note')

    def test_viewer_cannot_update_transaction(self):
        res = self.viewer_client.put(f'/api/transactions/{self.txn.id}/', {
            'notes': 'Should not work',
        }, format='json')
        self.assertIn(res.status_code, [
            status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND
        ])

    def test_admin_can_delete_transaction(self):
        txn = make_transaction(self.admin, '100.00')
        res = self.admin_client.delete(f'/api/transactions/{txn.id}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(Transaction.objects.filter(id=txn.id).exists())

    def test_create_with_negative_amount_fails(self):
        res = self.admin_client.post('/api/transactions/', {
            'amount': '-500.00',
            'type': 'income',
            'category': self.category.id,
            'date': '2024-03-15',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_with_invalid_type_fails(self):
        res = self.admin_client.post('/api/transactions/', {
            'amount': '500.00',
            'type': 'savings',
            'category': self.category.id,
            'date': '2024-03-15',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_with_missing_date_fails(self):
        res = self.admin_client.post('/api/transactions/', {
            'amount': '500.00',
            'type': 'income',
            'category': self.category.id,
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_analyst_can_filter_transactions(self):
        res = self.analyst_client.get('/api/transactions/?type=income')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_unauthenticated_request_denied(self):
        res = APIClient().get('/api/transactions/')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


class SummaryAPITest(TestCase):

    def setUp(self):
        self.admin = make_user('sum_api_admin', User.Role.ADMIN)
        self.analyst = make_user('sum_api_analyst', User.Role.ANALYST)
        self.viewer = make_user('sum_api_viewer', User.Role.VIEWER)
        self.admin_client = auth_client(self.admin)
        self.analyst_client = auth_client(self.analyst)
        self.viewer_client = auth_client(self.viewer)

        make_transaction(self.admin, '20000.00', Transaction.Type.INCOME)
        make_transaction(self.admin, '5000.00', Transaction.Type.EXPENSE)

    def test_all_roles_can_access_summary(self):
        for client in [self.admin_client, self.analyst_client, self.viewer_client]:
            res = client.get('/api/summary/')
            self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_summary_fields_present(self):
        res = self.admin_client.get('/api/summary/')
        for field in ['total_income', 'total_expense', 'balance', 'transaction_count']:
            self.assertIn(field, res.data)

    def test_viewer_cannot_access_category_breakdown(self):
        res = self.viewer_client.get('/api/summary/categories/')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_analyst_can_access_category_breakdown(self):
        res = self.analyst_client.get('/api/summary/categories/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_viewer_cannot_access_monthly_totals(self):
        res = self.viewer_client.get('/api/summary/monthly/')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_analyst_can_access_monthly_totals(self):
        res = self.analyst_client.get('/api/summary/monthly/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_monthly_totals_filtered_by_year(self):
        res = self.admin_client.get('/api/summary/monthly/?year=2024')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_invalid_year_returns_400(self):
        res = self.admin_client.get('/api/summary/monthly/?year=notayear')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_recent_activity_returns_list(self):
        res = self.viewer_client.get('/api/summary/recent/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsInstance(res.data, list)


class UserAPITest(TestCase):

    def setUp(self):
        self.admin = make_user('user_api_admin', User.Role.ADMIN)
        self.viewer = make_user('user_api_viewer', User.Role.VIEWER)
        self.admin_client = auth_client(self.admin)
        self.viewer_client = auth_client(self.viewer)

    def test_admin_can_list_users(self):
        res = self.admin_client.get('/api/users/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsInstance(res.data, list)

    def test_viewer_cannot_list_users(self):
        res = self.viewer_client.get('/api/users/')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_create_user(self):
        res = self.admin_client.post('/api/users/', {
            'username': 'brand_new_user',
            'password': 'securepass999',
            'email': 'brand@new.com',
            'role': 'analyst',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['role'], 'analyst')

    def test_viewer_cannot_create_user(self):
        res = self.viewer_client.post('/api/users/', {
            'username': 'hacker',
            'password': 'pass',
            'role': 'admin',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_update_user_role(self):
        res = self.admin_client.put(f'/api/users/{self.viewer.id}/', {
            'role': 'analyst',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['role'], 'analyst')

    def test_create_user_missing_password_fails(self):
        res = self.admin_client.post('/api/users/', {
            'username': 'nopassuser',
            'role': 'viewer',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_duplicate_username_fails(self):
        res = self.admin_client.post('/api/users/', {
            'username': 'user_api_viewer',  # already exists
            'password': 'somepass123',
            'role': 'viewer',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class AuditLogAPITest(TestCase):

    def setUp(self):
        self.admin = make_user('audit_admin', User.Role.ADMIN)
        self.viewer = make_user('audit_viewer', User.Role.VIEWER)
        self.admin_client = auth_client(self.admin)
        self.viewer_client = auth_client(self.viewer)

        # Trigger some audit log entries
        txn = make_transaction(self.admin, '1000.00')
        services.delete_transaction(self.admin, txn.id)

    def test_admin_can_view_audit_logs(self):
        res = self.admin_client.get('/api/audit/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsInstance(res.data, list)
        self.assertGreater(len(res.data), 0)

    def test_viewer_cannot_view_audit_logs(self):
        res = self.viewer_client.get('/api/audit/')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_audit_log_has_correct_fields(self):
        res = self.admin_client.get('/api/audit/')
        entry = res.data[0]
        for field in ['id', 'username', 'action', 'target_model', 'target_id', 'timestamp']:
            self.assertIn(field, entry)


class CategoryAPITest(TestCase):

    def setUp(self):
        self.admin = make_user('cat_admin', User.Role.ADMIN)
        self.viewer = make_user('cat_viewer', User.Role.VIEWER)
        self.admin_client = auth_client(self.admin)
        self.viewer_client = auth_client(self.viewer)

    def test_any_role_can_list_categories(self):
        for client in [self.admin_client, self.viewer_client]:
            res = client.get('/api/categories/')
            self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_admin_can_create_category(self):
        res = self.admin_client.post('/api/categories/', {'name': 'Crypto'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['name'], 'Crypto')

    def test_viewer_cannot_create_category(self):
        res = self.viewer_client.post('/api/categories/', {'name': 'Crypto'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_blank_category_name_fails(self):
        res = self.admin_client.post('/api/categories/', {'name': '   '}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

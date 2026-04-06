"""
python manage.py seed_data

Creates three demo users (one per role) with realistic transaction data
so the evaluator can immediately test every endpoint without manual setup.

Credentials:
    admin_user  / admin123    (role: admin)
    analyst_user / analyst123 (role: analyst)
    viewer_user  / viewer123  (role: viewer)
"""

import random
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction as db_transaction

from project.models import User, Category, Transaction
from project.services import seed_default_categories


INCOME_CATEGORIES = ['Salary', 'Freelance', 'Investment', 'Business']
EXPENSE_CATEGORIES = ['Food', 'Rent', 'Transport', 'Health', 'Shopping', 'Entertainment', 'Utilities']

INCOME_NOTES = [
    'Monthly salary credit', 'Freelance project payment', 'Dividend received',
    'Client invoice cleared', 'Bonus payment', 'Side project income',
]
EXPENSE_NOTES = [
    'Grocery shopping', 'Monthly rent', 'Metro card recharge', 'Doctor consultation',
    'Online order', 'Movie tickets', 'Electricity bill', 'Dinner with friends',
    'Uber ride', 'Gym membership', 'Internet bill', 'Coffee run',
]


def random_date(months_back=12):
    today = date.today()
    start = today - timedelta(days=months_back * 30)
    delta = today - start
    return start + timedelta(days=random.randint(0, delta.days))


class Command(BaseCommand):
    help = 'Seed database with demo users and realistic transaction data.'

    def handle(self, *args, **options):
        self.stdout.write('Seeding demo data...')

        with db_transaction.atomic():
            # Create users
            users_data = [
                ("admin_user",   "admin123",   "admin@finance.dev",   User.Role.ADMIN),
                ("analyst_user", "analyst123", "analyst@finance.dev", User.Role.ANALYST),
                ("viewer_user",  "viewer123",  "viewer@finance.dev",  User.Role.VIEWER),
            ]

            created_users = []
            for username, password, email, role in users_data:
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={'email': email, 'role': role},
                )
                if created:
                    user.set_password(password)
                    user.save()
                    seed_default_categories(user)
                    self.stdout.write(f'  Created user: {username} ({role})')
                else:
                    self.stdout.write(f'  User already exists: {username}')
                created_users.append(user)

            # Seed transactions for admin_user (most data there)
            admin_user = created_users[0]
            income_cats = list(Category.objects.filter(
                user=admin_user, name__in=INCOME_CATEGORIES
            ))
            expense_cats = list(Category.objects.filter(
                user=admin_user, name__in=EXPENSE_CATEGORIES
            ))

            if not Transaction.objects.filter(user=admin_user).exists():
                transactions = []

                # 6 months of regular salary income
                for i in range(6):
                    txn_date = date.today().replace(day=1) - timedelta(days=i * 30)
                    transactions.append(Transaction(
                        user=admin_user,
                        amount=Decimal('75000.00'),
                        type=Transaction.Type.INCOME,
                        category=Category.objects.get(user=admin_user, name='Salary'),
                        date=txn_date,
                        notes='Monthly salary credit',
                    ))

                # 40 random mixed transactions
                for _ in range(40):
                    is_income = random.random() < 0.3
                    if is_income:
                        amount = Decimal(str(round(random.uniform(5000, 50000), 2)))
                        category = random.choice(income_cats)
                        notes = random.choice(INCOME_NOTES)
                        t_type = Transaction.Type.INCOME
                    else:
                        amount = Decimal(str(round(random.uniform(200, 8000), 2)))
                        category = random.choice(expense_cats)
                        notes = random.choice(EXPENSE_NOTES)
                        t_type = Transaction.Type.EXPENSE

                    transactions.append(Transaction(
                        user=admin_user,
                        amount=amount,
                        type=t_type,
                        category=category,
                        date=random_date(6),
                        notes=notes,
                    ))

                Transaction.objects.bulk_create(transactions)
                self.stdout.write(f'  Created {len(transactions)} transactions for admin_user')

        self.stdout.write(self.style.SUCCESS('\nSeed complete. Login credentials:'))
        self.stdout.write('  admin_user   / admin123   (role: admin)')
        self.stdout.write('  analyst_user / analyst123 (role: analyst)')
        self.stdout.write('  viewer_user  / viewer123  (role: viewer)')

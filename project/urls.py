from django.urls import path
from . import views

urlpatterns = [
    # --- Auth ---
    path('auth/login/',  views.LoginView.as_view(),  name='login'),
    path('auth/logout/', views.LogoutView.as_view(), name='logout'),
    path('auth/me/',     views.MeView.as_view(),     name='me'),

    # --- Categories ---
    path('categories/',      views.CategoryListCreateView.as_view(), name='category-list'),
    path('categories/<int:pk>/', views.CategoryDeleteView.as_view(), name='category-delete'),

    # --- Transactions ---
    path('transactions/',          views.TransactionListCreateView.as_view(), name='transaction-list'),
    path('transactions/<int:pk>/', views.TransactionDetailView.as_view(),     name='transaction-detail'),

    # --- Summary & Analytics ---
    path('summary/',              views.SummaryView.as_view(),          name='summary'),
    path('summary/categories/',   views.CategoryBreakdownView.as_view(), name='summary-categories'),
    path('summary/monthly/',      views.MonthlyTotalsView.as_view(),     name='summary-monthly'),
    path('summary/recent/',       views.RecentActivityView.as_view(),    name='summary-recent'),

    # --- User management (admin only) ---
    path('users/',          views.UserListCreateView.as_view(), name='user-list'),
    path('users/<int:pk>/', views.UserDetailView.as_view(),     name='user-detail'),

    # --- Audit log (admin only) ---
    path('audit/', views.AuditLogView.as_view(), name='audit-log'),
]
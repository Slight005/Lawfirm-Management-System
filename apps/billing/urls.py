from django.urls import path

from apps.accounts.models import Role
from apps.accounts.permissions import role_required

from .views import (
    ExpenseCreateView,
    ExpenseListView,
    InvoiceCreateView,
    InvoiceDetailView,
    InvoiceListView,
    record_payment,
)

app_name = "billing"

urlpatterns = [
    path("", InvoiceListView.as_view(), name="invoice-list"),
    path("invoices/new/", InvoiceCreateView.as_view(), name="invoice-create"),
    path("invoices/<uuid:pk>/", InvoiceDetailView.as_view(), name="invoice-detail"),
    path("expenses/", ExpenseListView.as_view(), name="expense-list"),
    path("expenses/new/", ExpenseCreateView.as_view(), name="expense-create"),
    path(
        "invoices/<uuid:pk>/payments/",
        role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ACCOUNTANT)(record_payment),
        name="payment-create",
    ),
]

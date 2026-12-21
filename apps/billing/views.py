from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, FormView, ListView

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin

from . import services
from .forms import ExpenseForm, InvoiceForm, PaymentForm
from .selectors import expenses_for_user, invoices_for_user


FINANCE_ROLES = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ACCOUNTANT)


class InvoiceListView(RoleRequiredMixin, ListView):
    template_name = "billing/invoice_list.html"
    context_object_name = "invoices"
    paginate_by = 25
    allowed_roles = FINANCE_ROLES

    def get_queryset(self):
        return invoices_for_user(self.request.user).select_related("client", "matter")


class InvoiceCreateView(RoleRequiredMixin, FormView):
    template_name = "billing/invoice_form.html"
    form_class = InvoiceForm
    allowed_roles = FINANCE_ROLES

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        try:
            invoice = form.save()
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, "Invoice created.")
        return redirect("billing:invoice-detail", pk=invoice.pk)


class InvoiceDetailView(RoleRequiredMixin, DetailView):
    template_name = "billing/invoice_detail.html"
    context_object_name = "invoice"
    allowed_roles = FINANCE_ROLES

    def get_queryset(self):
        return invoices_for_user(self.request.user).select_related("client", "matter").prefetch_related("payments__recorded_by")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["payment_form"] = PaymentForm()
        return context


class ExpenseListView(RoleRequiredMixin, ListView):
    template_name = "billing/expense_list.html"
    context_object_name = "expenses"
    paginate_by = 25
    allowed_roles = FINANCE_ROLES

    def get_queryset(self):
        return expenses_for_user(self.request.user).select_related("matter", "recorded_by")


class ExpenseCreateView(RoleRequiredMixin, FormView):
    template_name = "billing/expense_form.html"
    form_class = ExpenseForm
    allowed_roles = FINANCE_ROLES

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        try:
            form.save()
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, "Expense recorded.")
        return redirect("billing:expense-list")


@require_POST
def record_payment(request, pk):
    invoice = get_object_or_404(invoices_for_user(request.user), pk=pk)
    form = PaymentForm(request.POST)
    if form.is_valid():
        try:
            services.record_payment(
                invoice_id=invoice.pk,
                actor=request.user,
                **form.cleaned_data,
            )
        except ValidationError as error:
            for message in error.messages:
                messages.error(request, message)
        else:
            messages.success(request, "Payment recorded.")
    else:
        for errors in form.errors.values():
            for message in errors:
                messages.error(request, message)
    return redirect("billing:invoice-detail", pk=invoice.pk)

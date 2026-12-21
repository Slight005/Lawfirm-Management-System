from django.db.models import Count, Sum
from django.utils import timezone

from apps.accounts.models import Role
from apps.billing.models import InvoicePayment, InvoiceStatus
from apps.billing.selectors import invoices_for_user
from apps.matters.models import Matter, MatterStatus
from apps.scheduling.models import ScheduleCategory, ScheduleStatus
from apps.scheduling.selectors import schedule_items_for_user


def report_data(user):
    data = {
        "can_view_finance": user.role
        in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ACCOUNTANT),
        "can_view_matters": user.role
        in (
            Role.SUPER_ADMIN,
            Role.MANAGING_PARTNER,
            Role.ADVOCATE,
            Role.LEGAL_ASSISTANT,
        ),
    }
    if data["can_view_matters"]:
        matters = Matter.objects.for_user(user)
        matter_counts = dict(
            matters.values("status")
            .annotate(count=Count("pk"))
            .values_list("status", "count")
        )
        data["matter_labels"] = [choice[1] for choice in MatterStatus.choices]
        data["matter_values"] = [
            matter_counts.get(choice[0], 0) for choice in MatterStatus.choices
        ]
        upcoming = schedule_items_for_user(user).filter(
            item_type__in=(ScheduleCategory.HEARING, ScheduleCategory.COURT_DEADLINE),
            status=ScheduleStatus.SCHEDULED,
            scheduled_for__gte=timezone.now(),
        )
        data["upcoming_court_events"] = upcoming.count()
        data["matter_total"] = matters.count()
    if data["can_view_finance"]:
        invoices = invoices_for_user(user)
        data["invoice_labels"] = [choice[1] for choice in InvoiceStatus.choices]
        invoice_counts = dict(
            invoices.values("status")
            .annotate(count=Count("pk"))
            .values_list("status", "count")
        )
        data["invoice_values"] = [
            invoice_counts.get(choice[0], 0) for choice in InvoiceStatus.choices
        ]
        data["invoice_total"] = invoices.count()
        financial_totals = []
        group_keys = invoices.values_list(
            "firm_id", "firm__name", "currency"
        ).distinct()
        for firm_id, firm_name, currency in group_keys:
            firm_invoices = invoices.filter(firm_id=firm_id, currency=currency)
            total = firm_invoices.aggregate(value=Sum("total"))["value"] or 0
            paid = InvoicePayment.objects.filter(
                invoice__in=firm_invoices
            ).aggregate(value=Sum("amount"))["value"] or 0
            financial_totals.append(
                {
                    "firm": firm_name,
                    "currency": currency,
                    "invoiced": total,
                    "paid": paid,
                    "outstanding": total - paid,
                }
            )
        data["financial_totals"] = financial_totals
    return data

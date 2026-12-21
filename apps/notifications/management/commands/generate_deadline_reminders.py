from django.core.management.base import BaseCommand, CommandError

from apps.notifications.services import generate_deadline_reminders


class Command(BaseCommand):
    help = "Create in-app reminders for court deadlines due within the specified days."

    def add_arguments(self, parser):
        parser.add_argument("--days-ahead", type=int, default=1)

    def handle(self, *args, **options):
        days_ahead = options["days_ahead"]
        if days_ahead < 0:
            raise CommandError("--days-ahead must be zero or greater.")
        created = generate_deadline_reminders(days_ahead=days_ahead)
        self.stdout.write(self.style.SUCCESS(f"Created {created} deadline reminder(s)."))

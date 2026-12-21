from apps.notifications.selectors import notifications_for_user

from .selectors import unread_messages_for_user


def header_counts(request):
    user = request.user
    if not user.is_authenticated:
        return {
            "unread_message_count": 0,
            "unread_notification_count": 0,
            "unread_total_count": 0,
        }

    message_count = unread_messages_for_user(user).count()
    notification_count = (
        notifications_for_user(user).filter(read_at__isnull=True).count()
    )
    return {
        "unread_message_count": message_count,
        "unread_notification_count": notification_count,
        "unread_total_count": message_count + notification_count,
    }

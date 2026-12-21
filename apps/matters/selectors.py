from .models import Matter


def matters_for_user(user):
    return Matter.objects.for_user(user)

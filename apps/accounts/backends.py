from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailOrUsernameBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        user_model = get_user_model()
        if username is None:
            username = kwargs.get(user_model.USERNAME_FIELD)
        if username is None or password is None:
            return None

        email_matches = list(
            user_model._default_manager.filter(email__iexact=username)[:2]
        )
        if len(email_matches) > 1:
            user_model().set_password(password)
            return None
        if email_matches:
            user = email_matches[0]
        else:
            username_matches = list(
                user_model._default_manager.filter(username__iexact=username)[:2]
            )
            if len(username_matches) > 1:
                user_model().set_password(password)
                return None
            if not username_matches:
                user_model().set_password(password)
                return None
            user = username_matches[0]

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

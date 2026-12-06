# Part 3. Django's built-in login and register forms, with Bootstrap classes and accessibility attributes added.
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError

from . import throttle


class StyledFormMixin:
    """Adds form-control, aria-invalid and aria-describedby so labels, hints and errors are announced."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-control'
            field.widget.attrs.setdefault('autocapitalize', 'none')
            if name == 'username':
                field.widget.attrs['autocomplete'] = 'username'
            described = []
            if field.help_text:
                described.append(f'id_{name}-help')
            if self.is_bound and name in self.errors:
                field.widget.attrs['class'] += ' is-invalid'
                field.widget.attrs['aria-invalid'] = 'true'
                described += [f'id_{name}-error-{i + 1}' for i in range(len(self.errors[name]))]
            if described:
                field.widget.attrs['aria-describedby'] = ' '.join(described)


class LoginForm(StyledFormMixin, AuthenticationForm):
    """Part 5. Django's login form plus the failed-login throttle (dashboard/throttle.py)."""

    throttled = False

    def clean(self):
        username = (self.cleaned_data.get('username') or '').strip().lower()
        ip = throttle.client_ip(self.request)
        wait = throttle.seconds_locked(username, ip)
        if wait:
            # Checked before the password, so a locked account cannot be probed during the pause.
            self.throttled = True
            raise ValidationError(throttle.wait_message(wait), code='throttled')
        try:
            cleaned = super().clean()
        except ValidationError as error:
            throttle.record_failure(username, ip)
            wait = throttle.seconds_locked(username, ip)
            if wait:
                self.throttled = True
                raise ValidationError(throttle.wait_message(wait), code='throttled')
            left = throttle.attempts_left(username, ip)
            if left <= 2:
                raise ValidationError(
                    [*error.error_list, ValidationError(
                        f'{left} more failed attempt{"" if left == 1 else "s"} will pause logging in for 15 minutes.',
                        code='attempts_left')])
            raise
        throttle.clear_failures(username, ip)
        return cleaned


class RegisterForm(StyledFormMixin, UserCreationForm):
    pass

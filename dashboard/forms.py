# Part 3. Django's built-in login and register forms, with Bootstrap classes and accessibility attributes added.
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm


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
    pass


class RegisterForm(StyledFormMixin, UserCreationForm):
    pass

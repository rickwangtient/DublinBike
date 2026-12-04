# Part 3. Creates (or updates) a demo login from the environment, so no password is ever stored in the repo.
#   DEMO_USER=demo DEMO_PASSWORD='...' python manage.py create_demo_user
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Create or update the demo user from the DEMO_USER and DEMO_PASSWORD environment variables. Skips if either is unset.'

    def handle(self, *args, **options):
        username = os.environ.get('DEMO_USER', '').strip()
        password = os.environ.get('DEMO_PASSWORD', '')
        if not username or not password:
            self.stdout.write('DEMO_USER or DEMO_PASSWORD not set: no demo user created.')
            return
        user, created = get_user_model().objects.get_or_create(username=username)
        user.set_password(password)
        user.save()
        # Never print the password.
        self.stdout.write(self.style.SUCCESS(f"Demo user '{username}' {'created' if created else 'updated'}."))

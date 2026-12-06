# Part 5. Failed login attempts, for the login throttle (dashboard/throttle.py).
from django.db import models


class FailedLogin(models.Model):
    """One failed login. Rows older than the lockout window are deleted when new ones are written.

    Stored in the database (not the local-memory cache) so the limit holds across the
    gunicorn workers on the VM. The password is never stored.
    """

    username = models.CharField(max_length=150, db_index=True)   # lower-cased
    ip = models.GenericIPAddressField()
    attempted_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-attempted_at']
        indexes = [models.Index(fields=['username', 'ip', 'attempted_at'], name='failedlogin_user_ip_time')]

    def __str__(self):
        return f'{self.username} from {self.ip} at {self.attempted_at:%Y-%m-%d %H:%M}'

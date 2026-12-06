"""Part 5. Login throttling: 5 failed logins per username + IP address in 15 minutes, then a pause.

There is also a looser per-IP limit (20 failures in 15 minutes, any usernames) against password spraying.
Failures are stored in the FailedLogin table, so every gunicorn worker sees the same count.

Client IP behind Caddy: Caddy's reverse_proxy sets X-Forwarded-For to the address it saw, and
(Caddy 2.5+, no trusted_proxies configured) ignores any X-Forwarded-For the client sent. So when
TRUST_PROXY_HEADERS=True (set in compose.prod.yaml, where only Caddy can reach Django) the
right-most X-Forwarded-For entry is the real client. Without it (development) REMOTE_ADDR is used,
so a client cannot pick its own IP by sending the header.
"""
import ipaddress
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

LIMIT = getattr(settings, 'LOGIN_FAILURE_LIMIT', 5)
IP_LIMIT = getattr(settings, 'LOGIN_IP_FAILURE_LIMIT', 20)
WINDOW = timedelta(minutes=getattr(settings, 'LOGIN_LOCKOUT_MINUTES', 15))


def client_ip(request):
    """The client's IP address, trusting X-Forwarded-For only behind our own proxy."""
    remote = request.META.get('REMOTE_ADDR', '') if request else ''
    if request is not None and getattr(settings, 'TRUST_PROXY_HEADERS', False):
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
        if forwarded:
            remote = forwarded.split(',')[-1].strip()
    try:
        return str(ipaddress.ip_address(remote))
    except ValueError:
        return '0.0.0.0'


def _recent(**filters):
    from .models import FailedLogin

    return FailedLogin.objects.filter(attempted_at__gte=timezone.now() - WINDOW, **filters)


def seconds_locked(username, ip):
    """0 if this username + IP may try to log in, otherwise seconds until the oldest counted failure expires."""
    for rows, limit in ((_recent(username=username, ip=ip), LIMIT), (_recent(ip=ip), IP_LIMIT)):
        if rows.count() >= limit:
            oldest = rows.order_by('-attempted_at')[limit - 1].attempted_at
            return max(1, int((oldest + WINDOW - timezone.now()).total_seconds()))
    return 0


def attempts_left(username, ip):
    return max(0, LIMIT - _recent(username=username, ip=ip).count())


def record_failure(username, ip):
    """Store one failure and drop rows that are older than the window."""
    from .models import FailedLogin

    FailedLogin.objects.filter(attempted_at__lt=timezone.now() - WINDOW).delete()
    FailedLogin.objects.create(username=username[:150], ip=ip)


def clear_failures(username, ip):
    """A successful login resets the count for that username + IP."""
    from .models import FailedLogin

    FailedLogin.objects.filter(username=username, ip=ip).delete()


def wait_message(seconds):
    minutes = max(1, -(-seconds // 60))   # round up
    return (f'Too many failed login attempts. For your security, logging in is paused for about '
            f'{minutes} minute{"" if minutes == 1 else "s"}. Please try again later.')

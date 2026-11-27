from functools import wraps
from django.core.cache import cache
from django.http import HttpResponse


def rate_limit(key_prefix, limit=5, period=60):
    """Allow at most `limit` POST requests per `period` seconds per IP address."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if request.method == 'POST':
                ip = request.META.get('REMOTE_ADDR', 'unknown')
                key = f'ratelimit:{key_prefix}:{ip}'
                count = cache.get(key, 0)
                if count >= limit:
                    return HttpResponse('Too many requests. Please try again later.', status=429)
                if count == 0:
                    cache.set(key, 1, period)
                else:
                    try:
                        cache.incr(key)
                    except ValueError:
                        cache.set(key, 1, period)
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator
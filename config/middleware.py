from django.conf import settings

ADMIN_PREFIX = "/admin/"


class SeparateAdminSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.cookie_map = {
            settings.SESSION_COOKIE_NAME: "admin_" + settings.SESSION_COOKIE_NAME,
            settings.CSRF_COOKIE_NAME: "admin_" + settings.CSRF_COOKIE_NAME,
        }

    def __call__(self, request):
        if not request.path.startswith(ADMIN_PREFIX):
            return self.get_response(request)

        # incoming: hide the app cookies, present the admin ones under the normal names
        for app_name, admin_name in self.cookie_map.items():
            request.COOKIES.pop(app_name, None)
            if admin_name in request.COOKIES:
                request.COOKIES[app_name] = request.COOKIES.pop(admin_name)

        response = self.get_response(request)

        # outgoing: rename any cookie Django set back to the admin name
        for app_name, admin_name in self.cookie_map.items():
            if app_name in response.cookies:
                morsel = response.cookies.pop(app_name)
                response.cookies[admin_name] = morsel.value
                response.cookies[admin_name].update(morsel)
                response.cookies[admin_name]["path"] = ADMIN_PREFIX
        return response
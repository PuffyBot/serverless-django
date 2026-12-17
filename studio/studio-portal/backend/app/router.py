from .my_http import MyError, MyReq, MyResp
from .controllers import admin_controller
from .controllers import user_controller
from .controllers import subscription_controller
from .controllers import stripe_controller
from .controllers import app_controller


class MyRouter:
    def __init__(self, path_handlers):
        self.path_handlers = path_handlers

    def add_handlers(self, handlers):
        self.path_handlers.extend(handlers)

    def route(self, req):
        req_method = req.method
        if req_method == 'OPTIONS':
            return MyResp()

        if req.path.startswith('/api/stripe/'):
            return stripe_controller.handle(req)

        req_path_parts = self.split_path(req.path)
        for (method, path, handler) in self.path_handlers:
            if req_method != method:
                continue
            (match, params) = self.path_match(req_path_parts, self.split_path(path))
            if match:
                return MyResp(handler(req, *params))
        raise MyError('Did not find the handler for path ' + req.path, 404)

    def path_match(self, req_path_parts, handler_path_parts):
        params = []
        if len(req_path_parts) != len(handler_path_parts):
            return (False, None)
        for i in range(len(req_path_parts)):
            req_path_part = req_path_parts[i]
            handler_path_part = handler_path_parts[i]
            if handler_path_part.startswith(':'):
                params.append(req_path_part)
            elif handler_path_part != req_path_part:
                return (False, None)
        return (True, tuple(params))

    def split_path(self, path):
        parts = []
        for s in path.split('/'):
            part = s.strip()
            if part:
                parts.append(part)
        return parts


def handle(event, context):
    try:
        req = MyReq(event)
        router = MyRouter([
            ('POST', '/api/user/auth-user', user_controller.auth_user),
            ('POST', '/api/user/verify-token', user_controller.verify_token),
            ('POST', '/api/user/send-login-link', user_controller.send_login_link),
            ('GET', '/api/subscription/get-user-subscriptions', subscription_controller.get_user_subscriptions),
            ('POST', '/api/subscription/create-subscription', subscription_controller.create_subscription),
            ('POST', '/api/subscription/delete-subscription', subscription_controller.delete_subscription),
            ('GET', '/api/subscription/get-subscription/:sub_id', subscription_controller.get_subscription),
            ('POST', '/api/subscription/update-sub-name/:sub_id', subscription_controller.update_name),
            ('GET', '/api/subscription/get-sub-payments/:sub_id', subscription_controller.get_sub_payments),
            ('GET', '/api/subscription/get-sub-app/:sub_id', subscription_controller.get_sub_app),
            ('GET', '/api/subscription/get-sub-app-repo-url/:sub_id', subscription_controller.get_sub_app_repo_url),
            ('POST', '/api/subscription/check-sub-app/:sub_id/:app_id', subscription_controller.check_sub_app),
            ('POST', '/api/subscription/update-sub-app-dev-box/:sub_id/:app_id', subscription_controller.update_sub_app_dev_box),
            ('POST', '/api/subscription/update-sub-app/:sub_id/:app_id', subscription_controller.update_sub_app),
            ('POST', '/api/subscription/create-subscription-app/:sub_id', subscription_controller.create_sub_app),
            ('POST', '/api/subscription/delete-subscription-app/:sub_id/:app_id', subscription_controller.delete_sub_app),
            ('POST', '/api/subscription/remove-sub-app-id/:sub_id/:app_id', subscription_controller.remove_sub_app_id),
            ('POST', '/api/subscription/stop-sub-app-dev-box/:sub_id/:app_id', subscription_controller.stop_sub_app_dev_box),
            ('POST', '/api/subscription/start-sub-app-dev-box/:sub_id/:app_id', subscription_controller.start_sub_app_dev_box),
            ('POST', '/api/app/check-name-availability', app_controller.check_name_availability),
            ('GET', '/api/app/get-active-apps', app_controller.get_active_apps),
        ])
        router.add_handlers(admin_controller.AdminRoutes)
        return router.route(req)
    except MyError as err:
        print('MyError: ' + err.message )
        return MyResp({ 'err': err.message }, err.code)
    except Exception as e:
        print(e)
        return MyResp({ 'err': str(e) }, 500)

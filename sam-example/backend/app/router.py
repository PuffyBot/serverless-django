from .my_http import MyError, MyReq, MyResp
from .controllers import admin_controller
from .controllers import user_controller


class MyRouter:
    def __init__(self, path_handlers):
        self.path_handlers = path_handlers

    def add_handlers(self, handlers):
        self.path_handlers.extend(handlers)

    def route(self, req):
        req_method = req.method
        if req_method == 'OPTIONS':
            return MyResp()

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
            ('POST', '/api/user/sign-out', user_controller.sign_out),
            ('POST', '/api/user/forget-password', user_controller.forget_password),
            ('POST', '/api/user/reset-password', user_controller.reset_password),
            ('POST', '/api/user/create-user', user_controller.create_user),
            ('POST', '/api/user/create-and-invite-user', user_controller.create_and_invite_user),
            ('POST', '/api/user/send-invite', user_controller.send_invite),
            ('POST', '/api/user/sign-up', user_controller.sign_up),
            ('GET', '/api/user/get-avatar-url', user_controller.get_avatar_url),
            ('POST', '/api/user/get-avatar-for-upload', user_controller.get_avatar_for_upload),
            ('POST', '/api/user/set-avatar', user_controller.set_avatar),
        ])
        router.add_handlers(admin_controller.AdminRoutes)
        return router.route(req)
    except MyError as err:
        print('MyError: ' + err.message )
        return MyResp({ 'err': err.message }, err.code)
    except Exception as e:
        print(e)
        return MyResp({ 'err': str(e) }, 500)

import functools
import simplejson as json
from decimal import Decimal
from .errors import MyError
from .models.user_model import UserModel


class MyReq:
    def __init__(self, event):
        self.path = event['path']
        self.method = event['httpMethod']
        if self.method == 'OPTIONS':
            return

        self.body = event.get('body', None)
        self.raw_body = event.get('body', None)
        if self.body:
            try:
                self.body = json.loads(self.body, parse_float=Decimal)
            except Exception as e:
                pass
        self.headers = event.get('headers', {})
        self.queryStringParameters = event.get('queryStringParameters', {})
        self.user = None
        self.token = self.headers.get('Authorization', None)

def MyResp(data=None, code=200):
    return {
        "statusCode": code,
        "body": json.dumps(data),
        "headers": {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Credentials': True,
            'Access-Control-Allow-Headers': 'Content-Type, Access-Control-Allow-Headers, Authorization, X-Requested-With, Origin, Accept, X-Token, X-AppToken',
            'Access-Control-Allow-Methods': 'PUT, GET, POST, DELETE, OPTIONS'
        },
    }

def check_groups(user, groups):
    if not user:
        raise MyError('Cannot find user!', 403)
    for g in user.groups:
        if g in groups:
            return
    raise MyError('Your group is not allowed!', 403)

def group_required(groups=[]):
    def _my_decorator(controller):
        def _decorator(req, *args, **kwargs):
            check_groups(req.user, groups)
            return controller(req, *args, **kwargs)
        return _decorator
    return _my_decorator

def check_user(req):
    if req.token:
        req.user = UserModel.get_by_token(req.token)
    if not req.user:
        raise MyError('Cannot find user!', 403)
    if req.user.token_expired():
        raise MyError('Invalid token!', 403)

def user_required(controller):
    @functools.wraps(controller)
    def _decorator(req, *args, **kwargs):
        check_user(req)
        req.user.update_token_used_at()
        return controller(req, *args, **kwargs)
    return _decorator

def admin_required(controller):
    @functools.wraps(controller)
    def _decorator(req, *args, **kwargs):
        check_user(req)
        if not req.user.isAdmin:
            raise MyError('Not admin!', 403)
        req.user.update_token_used_at()
        return controller(req, *args, **kwargs)
    return _decorator

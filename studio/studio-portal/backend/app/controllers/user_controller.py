from ..my_http import MyError, user_required
from ..models.user_model import UserModel
from ..models.subscription_model import SubscriptionModel
from ..services import ses_service

def send_login_link(req):
    email = req.body['email'].strip()
    origin = req.body['origin']
    if not email:
        raise MyError('email is required', 400)
    user = UserModel.get_by_email(email)
    first = user == None
    if user:
        if user.token_expired():
            user.update_token()
        else:
            user.update_token_used_at()
    else:
        user = UserModel.create_by_email(email)
        SubscriptionModel.make_free_subscription(user)
    send_login_email(user, origin)
    return {'ok': True, 'first': first}


def send_login_email(user, origin):
    login_link = origin + '?token=' + user.token
    body_text = 'Please click the link below to login Serverless Django Studio:\n' + login_link
    body_html = '<html><body><p>Please click the link below to login Serverless Django Studio:</p><p><a href=\"' + login_link + '\" style=\"text-decoration:none;padding: 10px 20px;background-color:#007bff;color:#ffffff;font-family:sans-serif;font-weight:bold;border:none;border-radius:4px;\" target=\"_blank\">login</a></p></body></html>'
    recipents = [user.email]
    ses_service.send_email(recipents, 'Serverless Django Studio login', body_text, body_html)

def auth_user(req):
    # req.body is None when absent, or the raw string if it isn't valid JSON.
    body = req.body if isinstance(req.body, dict) else {}
    email = body.get('email')
    password = body.get('password')
    if not isinstance(email, str) or not email or not isinstance(password, str) or not password:
        raise MyError('email and password are required', 400)
    user = UserModel.auth_user(email, password)
    user.update_token()
    return {
        'email': user.email,
        'username': user.username,
        'groups': user.groups,
        'token': user.token,
        'isAdmin': user.isAdmin,
    }

@user_required
def verify_token(req):
    user = req.user
    return {
        'email': user.email,
        'username': user.username,
        'groups': user.groups,
        'token': user.token,
        'isAdmin': user.isAdmin,
    }

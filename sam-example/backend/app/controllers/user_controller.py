import re
import secrets
from ..my_http import MyError, user_required, admin_required
from ..services import config_service
from ..models.user_model import UserModel, INVALID_RESET_LINK


def auth_user(req):
    # req.body is None when absent, or the raw string if it isn't valid JSON.
    body = req.body if isinstance(req.body, dict) else {}
    email = body.get('email')
    password = body.get('password')
    if not isinstance(email, str) or not email or not isinstance(password, str) or not password:
        raise MyError('email and password are required', 400)
    user = UserModel.auth_user(email, password)
    user.create_or_update_token()
    return user.to_json_with_token()

def forget_password(req):
    body = req.body if isinstance(req.body, dict) else {}
    email = body.get('email')
    if not isinstance(email, str) or not email.strip():
        raise MyError('email is required', 400)
    user = UserModel.get_by_email(email.strip())
    # Answer the same whether or not the user exists, so this cannot be used to find out who has an account.
    if user:
        user.send_reset_password()
    return {'ok': True}

def reset_password(req):
    # Body: {email, key, password}: the email and key from the reset-password link, and the new password.
    body = req.body if isinstance(req.body, dict) else {}
    email = body.get('email')
    key = body.get('key')
    password = body.get('password')
    if not isinstance(email, str) or not email.strip() or not isinstance(key, str) or not key:
        raise MyError(INVALID_RESET_LINK, 400)
    if not isinstance(password, str) or len(password) < 8:
        raise MyError('The password must be at least 8 characters', 400)
    user = UserModel.get_by_email(email.strip())
    # The same error for an unknown email as for a wrong key, so this cannot tell who has an account.
    if not user:
        raise MyError(INVALID_RESET_LINK, 400)
    user.reset_password_with_key(key, password)
    return {'ok': True}

EMAIL_PATTERN = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

def sign_up(req):
    # Body: {email}. Only when the OPEN_SIGN_UP setting is YES. Creates a user (username from the email, not an
    # admin, no groups) with a random password, and emails a link (valid 3 days) to set their own.
    # The answer is the same whether or not the email already has an account, so this cannot be used to find
    # out who has one: for an existing account, the email is a reset-password link instead (no new user).
    if config_service.get('OPEN_SIGN_UP') != 'YES':
        raise MyError('Sign up is not open', 403)
    body = req.body if isinstance(req.body, dict) else {}
    email = body.get('email')
    if not isinstance(email, str) or not EMAIL_PATTERN.match(email.strip()):
        raise MyError('A valid email is required', 400)
    email = email.strip().lower()
    try:
        user = UserModel.get_by_email(email)
        if user:
            user.send_reset_password()
        else:
            # Only the email from the request: nothing else (such as isAdmin or groups) is taken from it.
            user = _create_user_from_body({'email': email})
            user.send_reset_password(invite=True)
    except MyError as e:
        if e.code == 400:
            raise
        print('Sign up failed for an email: %s' % e.message)   # e.g. 409 from a sign-up at the same moment
    except Exception as e:
        # The user can still finish with forget-password; do not tell this caller more than anyone else.
        print('Sign up email failed: %r' % e)
    return {'ok': True}

def _create_user_from_body(body):
    """Create a user from an admin's {email, username?, groups?, isAdmin?}, with a random password that no one
    knows: the user sets their own from an invite or forget-password link."""
    email = body.get('email')
    if not isinstance(email, str) or not EMAIL_PATTERN.match(email.strip()):
        raise MyError('A valid email is required', 400)
    # Lowercase, as the sign-in and forget-password forms send it: the email is looked up exactly as stored.
    email = email.strip().lower()
    username = body.get('username')
    if username is None or (isinstance(username, str) and not username.strip()):
        username = email.split('@', 1)[0]
    if not isinstance(username, str):
        raise MyError('username must be a string', 400)
    groups = body.get('groups') or []
    if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
        raise MyError('groups must be a list of strings', 400)
    is_admin = body.get('isAdmin', False)
    if not isinstance(is_admin, bool):
        raise MyError('isAdmin must be true or false', 400)
    return UserModel.create({     # 409 if the email already has a user
        'email': email,
        'username': username.strip(),
        'groups': groups,
        'isAdmin': is_admin,
        'password': secrets.token_urlsafe(32),
        'avatar': '',
    })

@admin_required
def create_user(req):
    # Body: {email, username?, groups?, isAdmin?}. Returns the new user. They can set a password with
    # forget-password, or an admin can invite them later (send-invite).
    body = req.body if isinstance(req.body, dict) else {}
    return _create_user_from_body(body).to_json()

@admin_required
def create_and_invite_user(req):
    # Body: as create_user. Creates the user and emails an invite link (valid 3 days) to set their password.
    # Returns the new user with `invited`; when the email failed, `invited` is False with an `inviteError`
    # (the user still exists: send the invite again with send-invite).
    body = req.body if isinstance(req.body, dict) else {}
    user = _create_user_from_body(body)
    data = user.to_json()
    try:
        data['invited'] = user.send_reset_password(invite=True)
    except Exception as e:
        print('Invite email failed: %r' % e)
        data['invited'] = False
        data['inviteError'] = 'The user was created, but the invite email could not be sent'
    return data

@admin_required
def send_invite(req):
    # Body: {id} of an existing user. Emails them an invite link (valid 3 days) to set their password; a link
    # sent earlier keeps working (same key). Returns {invited}, False with an `error` when an email was sent to
    # this user too recently (user_model's RESET_EMAIL_INTERVAL and RESET_EMAILS_PER_DAY) or SES failed.
    body = req.body if isinstance(req.body, dict) else {}
    user_id = body.get('id')
    if not isinstance(user_id, str) or not user_id:
        raise MyError('id is required', 400)
    user = UserModel.get(user_id)
    if not user:
        raise MyError('No such user', 404)
    try:
        invited = user.send_reset_password(invite=True)
    except Exception as e:
        print('Invite email failed: %r' % e)
        return {'invited': False, 'error': 'The invite email could not be sent'}
    if not invited:
        return {'invited': False, 'error': 'An email was sent to this user too recently. Please try again later.'}
    return {'invited': True}

@user_required
def sign_out(req):
    # Server-side sign-out: the token stops working in every session of this user.
    req.user.revoke_token()
    return {'ok': True}

@user_required
def verify_token(req):
    user = req.user
    return user.to_json_with_token()

@user_required
def get_avatar_url(req):
    return {'avatarUrl': req.user.get_avatar()}

@user_required
def get_avatar_for_upload(req):
    # Body: {filename}. Returns {id, ..., postUrl: {url, fields}, maxSize}: POST the file to postUrl.url as a
    # form with every field in postUrl.fields, a Content-Type field (image/...), and the file last, then call
    # set-avatar with the id.
    body = req.body if isinstance(req.body, dict) else {}
    filename = body.get('filename')
    if not isinstance(filename, str) or not filename.strip():
        raise MyError('filename is required', 400)
    return req.user.get_avatar_for_upload(filename)

@user_required
def set_avatar(req):
    # Body: {fileId}: the id from get-avatar-for-upload, once the upload has finished.
    body = req.body if isinstance(req.body, dict) else {}
    req.user.set_avatar(body.get('fileId'))
    return {'avatarUrl': req.user.get_avatar()}

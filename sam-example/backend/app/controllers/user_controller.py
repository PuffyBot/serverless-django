from ..my_http import MyError, user_required
from ..models.user_model import UserModel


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

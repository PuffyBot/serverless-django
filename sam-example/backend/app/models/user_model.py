import bcrypt, uuid, secrets, string
import time
import html
import urllib.parse
from .model import Model
from .s3_file_model import S3FileModel
from ..services import dynamo_service
from ..services import config_service
from ..services.ses_service import send_email
from ..errors import MyError
from botocore.exceptions import ClientError

AVATAR_MAX_SIZE = 5 * 1024 * 1024   # bytes
RESET_PASSWORD_TTL = 3 * 60 * 60            # seconds a reset-password link works
RESET_PASSWORD_INVITE_TTL = 3 * 24 * 60 * 60  # seconds an invite link works
# Reset-password emails to one user: at most one per RESET_EMAIL_INTERVAL seconds, and RESET_EMAILS_PER_DAY a day,
# so forget-password (which anyone can call) cannot flood an inbox or use up the SES sending quota.
RESET_EMAIL_INTERVAL = 60
INVALID_RESET_LINK = 'This link is invalid or has expired. Please request a new one.'
RESET_EMAILS_PER_DAY = 10


class UserModel(Model):
    TableName = 'sam-example.users'
    GSIs = {
        'emailGSI': 'email',
        'tokenGSI': 'token',
    }
    # types: bool | enum | int | float | timestamp (seconds) | str | text | email | password | list (strs) | obj (all others)
    # modifiers: readonly, hidden, auto, required (only effectve on str)
    # timestamp auto can be done in base Model, need to change to auto-create / auto-update
    Fields = [
        ('id', 'str'),
        ('email', 'email', 'readonly'),
        ('username', 'str', 'required'),
        ('encryptedPassword', 'password'),
        ('isAdmin', 'bool'),
        ('groups', 'list'),
        ('token', 'str', 'hidden'),
        ('tokenUsedAt', 'timestamp', 'auto'),
        ('devBox', 'obj'),
        ('avatar', 'str'),
        ('resetPassword', 'obj'),  # { key, expiresAt }
        ('createdAt', 'timestamp', 'auto-create'),
        ('updatedAt', 'timestamp', 'auto-update'),
    ]

    def __init__(self, data={}):
        super().__init__(data)
        self.data.pop('encryptedPassword', None)
        self.data.pop('token', None)

    def token_expired(self):
        if not self.tokenUsedAt:
            return False
        return int(time.time()) - self.tokenUsedAt > 24 * 60 * 60

    def create_or_update_token(self):
        """Keep a token that has not expired (and mark it used now), or else make a new one. Returns the token."""
        # token_expired() is False when tokenUsedAt is unset, so a user who never had a token needs the check too.
        if self.token and not self.token_expired():
            self.update_token_used_at()
            return self.token
        return self._set_new_token()

    def revoke_token(self):
        """Sign the user out of every session: the token is shared by all of them, so replace it with a new one
        that no session holds. (It is not removed: `token` is the key of tokenGSI, so it must stay a string.)
        The next login gets this new token."""
        self._set_new_token()

    def _set_new_token(self):
        new_token = secrets.token_urlsafe(64)
        timestamp = int(time.time())
        updates = {
            'token': new_token,
            'tokenUsedAt': timestamp,
            'updatedAt': timestamp,
        }
        table = dynamo_service.get_table(UserModel.TableName)
        dynamo_service.update_item(table, 'id', self.id, updates)
        self.token = self.data['token'] = new_token
        self.tokenUsedAt = self.data['tokenUsedAt'] = timestamp
        self.updatedAt = self.data['updatedAt'] = timestamp
        return new_token
    
    def update_token_used_at(self):
        timestamp = int(time.time())
        table = dynamo_service.get_table(UserModel.TableName)
        dynamo_service.update_item(table, 'id', self.id, {'tokenUsedAt': timestamp})
        self.tokenUsedAt = self.data['tokenUsedAt'] = timestamp

    def to_json(self):
        return {
            'id': self.id,
            'email': self.email,
            'username': self.username,
            'groups': self.groups,
            'isAdmin': self.isAdmin,
            'createdAt': self.createdAt,
            'updatedAt': self.updatedAt,
        }

    def to_json_with_token(self):
        data = self.to_json()
        data['token'] = self.token
        data['tokenUsedAt'] = self.tokenUsedAt
        return data

    def get_avatar(self):
        """A presigned URL of the user's avatar, or '' when there is none (or it cannot be read)."""
        if not self.avatar:
            return ''
        try:
            avatar_file = S3FileModel.get(self.avatar)
            return avatar_file.get_url() if avatar_file else ''
        except Exception as e:
            print('Avatar S3 error: ' + str(e))
        return ''

    def get_avatar_for_upload(self, filename):
        """An upload URL for a new avatar: an image of at most AVATAR_MAX_SIZE. Upload to it, then call
        set_avatar with the returned id."""
        s3_item = S3FileModel.create_with_upload_url(filename, max_size=AVATAR_MAX_SIZE,
                                                     content_type_prefix='image/', owner_id=self.id)
        return s3_item.data

    def set_avatar(self, file_id):
        """Make an uploaded file the user's avatar: it must be one of the user's and be in S3 already."""
        avatar_file = S3FileModel.get(file_id) if isinstance(file_id, str) and file_id else None
        if not avatar_file or avatar_file.ownerId != self.id:
            raise MyError('No such file', 404)
        if not avatar_file.is_uploaded():
            raise MyError('The file has not been uploaded', 400)
        UserModel.update(self.id, {'avatar': file_id})
        self.avatar = self.data['avatar'] = file_id

    def send_reset_password(self, invite=False):
        """Make sure the user has a reset-password key that has not expired, and email them a link to set their
        password with it. An invite gets 3 days; a reset at least 3 hours. The link opens the APP_URL setting
        (https://<CloudFront domain>), never a URL from the request: that would let anyone have a genuine
        email send the key to their own site.

        Returns False, and sends nothing, when the user had one too recently (RESET_EMAIL_INTERVAL,
        RESET_EMAILS_PER_DAY): the earlier email's link still works."""
        app_url = config_service.get('APP_URL')
        if not isinstance(app_url, str) or not app_url.startswith(('https://', 'http://')):
            raise MyError('No valid APP_URL set', 500)
        app_url = app_url.rstrip('/')
        now = int(time.time())
        expires_in = RESET_PASSWORD_INVITE_TTL if invite else RESET_PASSWORD_TTL
        current = self.resetPassword if isinstance(self.resetPassword, dict) else None

        last_sent_at = int(current['lastSentAt']) if current and current.get('lastSentAt') is not None else None
        day_start = int(current.get('dayStart') or 0) if current else 0
        day_count = int(current.get('dayCount') or 0) if current else 0
        if last_sent_at is not None and now - last_sent_at < RESET_EMAIL_INTERVAL:
            return False
        if now - day_start >= 24 * 60 * 60:
            day_start, day_count = now, 0
        if day_count >= RESET_EMAILS_PER_DAY:
            return False

        if current and current.get('key') and int(current.get('expiresAt') or 0) > now:
            # Keep the key, so a link already sent still works.
            expires_at = now + expires_in
            if not invite:
                expires_at = max(int(current['expiresAt']), expires_at)
            reset_password = {'key': current['key'], 'expiresAt': expires_at}
        else:
            reset_password = {'key': secrets.token_urlsafe(32), 'expiresAt': now + expires_in}
        reset_password.update({'lastSentAt': now, 'dayStart': day_start, 'dayCount': day_count + 1})

        # Write only if no one else sent one since this user was read: many requests at once all read the same
        # lastSentAt, and only the first of them may send.
        if last_sent_at is None:
            condition, values = 'attribute_not_exists(#rp.#last)', {}
        else:
            condition, values = '#rp.#last = :last', {':last': last_sent_at}
        table = dynamo_service.get_table(UserModel.TableName)
        try:
            table.update_item(
                Key={'id': self.id},
                UpdateExpression='SET #rp = :rp, #updatedAt = :now',
                ConditionExpression=condition,
                ExpressionAttributeNames={'#rp': 'resetPassword', '#last': 'lastSentAt', '#updatedAt': 'updatedAt'},
                ExpressionAttributeValues={':rp': reset_password, ':now': now, **values},
            )
        except ClientError as e:
            if e.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException':
                return False
            raise
        self.resetPassword = self.data['resetPassword'] = reset_password
        self.updatedAt = self.data['updatedAt'] = now

        # urlencode, as an email may hold '+' (which would read as a space) and other special characters.
        query = urllib.parse.urlencode({'email': self.email, 'key': reset_password['key']})
        link = app_url + '/user/reset-password?' + query
        message = 'Hello from ' + app_url + '! Please use the link below to set your password.'
        subject = 'You are invited to ' + app_url if invite else 'Reset your password for ' + app_url
        body_text = message + '\n\n' + link + '\n'
        body_html = (
            '<p>' + html.escape(message) + '</p>'
            '<p><a href="' + html.escape(link) + '" style="text-decoration:none;padding: 10px 20px;'
            'background-color:#007bff;color:#ffffff;font-family:sans-serif;font-weight:bold;border:none;'
            'border-radius:4px;" target="_blank">link</a></p>'
        )
        send_email([self.email], subject, body_text, body_html)
        return True

    def reset_password_with_key(self, key, password):
        """Set a new password with the key from a reset-password (or invite) link, then sign the user out of
        every session. The key works once: it is removed here (the rate-limit counters are kept, so using a link
        does not allow more emails). Any wrong, used or expired key gives the same error."""
        if not isinstance(password, str) or len(password) < 8:
            raise MyError('The password must be at least 8 characters', 400)
        current = self.resetPassword if isinstance(self.resetPassword, dict) else {}
        stored_key = current.get('key')
        now = int(time.time())
        if not isinstance(key, str) or not isinstance(stored_key, str) or \
                not secrets.compare_digest(key.encode('utf-8'), stored_key.encode('utf-8')) or \
                int(current.get('expiresAt') or 0) <= now:
            raise MyError(INVALID_RESET_LINK, 400)
        reset_password = {k: v for k, v in current.items() if k not in ('key', 'expiresAt')}
        encrypted = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        table = dynamo_service.get_table(UserModel.TableName)
        try:
            # Only if the key is still there: two requests with the same link cannot both set a password.
            table.update_item(
                Key={'id': self.id},
                UpdateExpression='SET #pw = :pw, #rp = :rp, #updatedAt = :now',
                ConditionExpression='#rp.#key = :key',
                ExpressionAttributeNames={'#pw': 'encryptedPassword', '#rp': 'resetPassword', '#key': 'key',
                                          '#updatedAt': 'updatedAt'},
                ExpressionAttributeValues={':pw': encrypted, ':rp': reset_password, ':now': now, ':key': stored_key},
            )
        except ClientError as e:
            if e.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException':
                raise MyError(INVALID_RESET_LINK, 400)
            raise
        self.resetPassword = self.data['resetPassword'] = reset_password
        self.updatedAt = self.data['updatedAt'] = now
        self.revoke_token()   # sessions signed in with the old password stop working

    @staticmethod
    def auth_user(email, password):
        # email is a GSI attribute, not the table key, so query the index.
        user = UserModel.get_by_email(email)
        if not user:
            raise MyError('The user does not exist.', 403)
        if not user.encryptedPassword:
            raise MyError('Password not set.', 403)
        if bcrypt.checkpw(password.encode('utf-8'), user.encryptedPassword.encode('utf-8')):
            return user
        raise MyError('Failed to authenticate user.', 403)

    @classmethod
    def get_by_email(cls, email):
        if not email:
            raise MyError('No email', 400)
        return UserModel.get_by_index('emailGSI', email)

    @classmethod
    def get_by_token(cls, token):
        if not token:
            raise MyError('No token', 400)
        return UserModel.get_by_index('tokenGSI', token)

    @classmethod
    def create(cls, data):
        table = dynamo_service.get_table(UserModel.TableName)
        data['id'] = str(uuid.uuid4())
        # email is a GSI key, so it must be a non-empty string.
        if not data.get('email') or not isinstance(data['email'], str):
            raise MyError('Invalid email', 400)
        # DynamoDB can't enforce uniqueness on a GSI, so check before writing.
        if UserModel.get_by_email(data['email']):
            raise MyError('A user with this email already exists', 409)
        data['username'] = html.escape(data.get('username', ''))
        password = data.get('password')
        if not password or not isinstance(password, str) or len(password) < 8:
            raise MyError('Invalid password', 400)
        data['encryptedPassword'] = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        alphabet = string.ascii_letters + string.digits
        data['token'] = ''.join(secrets.choice(alphabet) for i in range(64))
        timestamp = int(time.time())
        data.pop('tokenUsedAt', None)
        data['createdAt'] = timestamp
        data['updatedAt'] = timestamp
        data.pop('password', None)
        # Only persist attributes defined in Fields; drop anything else the caller sent.
        field_names = {f[0] for f in cls.Fields}
        data = {k: v for k, v in data.items() if k in field_names}
        dynamo_service.create_item(table, data, 'id')
        item = UserModel(data)
        return item

    @classmethod
    def update(cls, key_value, updates):
        if 'username' in updates:
            updates['username'] = html.escape(updates['username'])
        # Never accept a raw hash from the caller; only set it from 'password'.
        updates.pop('encryptedPassword', None)
        password = updates.pop('password', None)
        if password is not None and (not isinstance(password, str) or len(password) < 8):
            raise MyError('Invalid password', 400)
        if password:
            updates['encryptedPassword'] = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        table = dynamo_service.get_table(UserModel.TableName)
        data = {}
        for field in cls.Fields[1:]:
            if field[0] in ['token', 'tokenUsedAt', 'createdAt', 'updatedAt']:
                continue
            field_name = field[0]
            if field_name in updates:
                data[field_name] = updates[field_name]
        data['updatedAt'] = int(time.time())
        dynamo_service.update_item(table, 'id', key_value, data)
        item = dynamo_service.get_item(table, 'id', key_value)
        return UserModel(item)

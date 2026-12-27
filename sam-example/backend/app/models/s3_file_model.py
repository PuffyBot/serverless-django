import re
import uuid
from .model import Model
from ..errors import MyError
from ..services import config_service
from ..services.s3_service import create_presigned_url, create_presigned_post, object_exists

PREFIX = 'uploaded/'
DEFAULT_MAX_SIZE = 50 * 1024 * 1024   # bytes: the largest file an upload URL accepts, unless the caller says less
MAX_KEY_NAME_LENGTH = 100
UNSAFE_KEY_CHARS = re.compile(r'[^A-Za-z0-9._-]+')


def key_name(filename):
    """The last part of an S3 key for `filename`: no folders, only letters, digits, '.', '_' and '-'."""
    name = filename.replace('\\', '/').rsplit('/', 1)[-1]
    name = UNSAFE_KEY_CHARS.sub('_', name).strip('._')
    if len(name) > MAX_KEY_NAME_LENGTH:
        stem, dot, ext = name.rpartition('.')
        name = (stem[:MAX_KEY_NAME_LENGTH - len(ext) - 1] + '.' + ext) if dot and len(ext) <= 10 \
            else name[:MAX_KEY_NAME_LENGTH]
    return name or 'file'


class S3FileModel(Model):
    TableName = 'sam-example.s3-files'
    Fields = [
        ('id', 'str'),
        ('filename', 'str'),
        ('bucket', 'str'),
        ('key', 'str'),
        ('ownerId', 'str'),
        ('createdAt', 'timestamp', 'auto-create'),
        ('updatedAt', 'timestamp', 'auto-update'),
    ]

    def get_url(self):
        """A presigned URL to download the file, valid for an hour."""
        return create_presigned_url(self.bucket, self.key)

    def to_json_with_url(self):
        self.data['url'] = self.get_url()
        return self.data

    def is_uploaded(self):
        return object_exists(self.bucket, self.key)

    @classmethod
    def create_with_upload_url(cls, filename, bucket=None, key=None, max_size=DEFAULT_MAX_SIZE,
                               content_type_prefix=None, owner_id=None):
        """Record a file to be uploaded, with a presigned POST for the browser to upload it to S3.

        `max_size` (bytes, at most DEFAULT_MAX_SIZE) and `content_type_prefix` (such as 'image/') are enforced
        by S3 itself: an upload that breaks them is refused. With a prefix, the browser must send a Content-Type
        form field that starts with it. `bucket` defaults to the S3_FILES_BUCKET setting. Returns the item, whose data has `postUrl` ({url, fields})."""
        if not isinstance(filename, str) or not filename.strip():
            raise MyError('filename is required', 400)
        if not isinstance(max_size, int) or not 0 < max_size <= DEFAULT_MAX_SIZE:
            raise MyError('max_size must be between 1 and ' + str(DEFAULT_MAX_SIZE) + ' bytes', 400)
        bucket = bucket or config_service.get('S3_FILES_BUCKET')
        if not bucket:
            raise MyError('No S3_FILES_BUCKET set', 500)
        file_id = str(uuid.uuid4())
        data = {
            'id': file_id,
            'filename': filename.strip()[:255],
            'bucket': bucket,
            'key': key or (PREFIX + file_id + '/' + key_name(filename)),
            'ownerId': owner_id,
        }
        conditions = [['content-length-range', 1, max_size]]
        if content_type_prefix:
            conditions.append(['starts-with', '$Content-Type', content_type_prefix])
        post = create_presigned_post(data['bucket'], data['key'], conditions=conditions)
        item = cls.create(data)
        item.data['postUrl'] = post
        item.data['maxSize'] = max_size
        return item

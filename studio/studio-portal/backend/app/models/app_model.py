import requests
from .model import Model
from ..services import s3_service

APP_STATUSES = ['Creating', 'Initializing', 'Ready', 'Failed', 'Deleting', 'Deleted']

class AppModel(Model):
    TableName = 'studio-portal-apps'
    GSIs = {
        'nameGSI': 'name',
        'statusGSI': 'status',
        'accountRegionGSI': 'accountRegion',
    }
    Fields = [
        ('id', 'str'),
        ('subscriptionId', 'str'),
        ('name', 'str', 'required'),
        ('accountRegion', 'str'),
        ('s3Bucket', 'str'),
        ('status', 'enum', APP_STATUSES),
        ('url', 'str'),
        ('initPassword', 'str'),
        ('devBox', 'obj'),
        ('createdAt', 'timestamp', 'auto-create'),
        ('updatedAt', 'timestamp', 'auto-update'),
    ]

    def get_dev_box_status(self, token):
        if not self.devBox or not self.devBox.get('url'):
            return None
        status_url = self.devBox['url'] + '/dev-box/status'
        data = {'token': token, 'repo': self.name}
        resp = requests.post(status_url, json=data, timeout=30)
        if resp.status_code != 200:
            return None
        return resp.json()

    def get_repo_download_url(self):
        bucket_name = self.s3Bucket
        object_name = self.name + '/refs/heads/main/repo.zip'
        return s3_service.create_presigned_url(bucket_name, object_name)

    @classmethod
    def query_all(cls, index_name, index_value):
        items = []
        start_key = None
        while True:
            result = cls.query(index_name, index_value, start_key=start_key)
            items.extend(result['items'])
            start_key = result.get('lastKey')
            if not start_key:
                return items


import requests
from .model import Model

APP_STATUSES = ['Creating', 'Initializing', 'Ready', 'Failed', 'Deleting', 'Deleted']

class AppModel(Model):
    TableName = 'studio-portal-apps'
    GSIs = {}
    Fields = [
        ('id', 'str'),
        ('name', 'str', 'required'),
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

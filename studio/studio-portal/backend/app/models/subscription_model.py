from .model import Model
import time
from .model import Model
from datetime import datetime
from dateutil.relativedelta import relativedelta

SUB_STATUSES = ['Not started', 'Active', 'Expired']

def add_days_time(start_time, days):
    date = datetime.fromtimestamp(start_time)
    new_date = date + relativedelta(days=days)
    end_time = int(new_date.timestamp())
    return end_time

def add_months_time(start_time, months):
    date = datetime.fromtimestamp(start_time)
    new_date = date + relativedelta(months=months)
    end_time = int(new_date.timestamp())
    return end_time

class SubscriptionModel(Model):
    TableName = 'studio-portal-subscriptions'
    GSIs = {
        'userIdGSI': 'userId',
    }
    Fields = [
        ('id', 'str'),
        ('userId', 'str'),
        ('name', 'str', 'required'),
        ('status', 'enum', SUB_STATUSES),
        ('appId', 'str'),
        ('startTime', 'timestamp'),
        ('endTime', 'timestamp'),
        ('createdAt', 'timestamp', 'auto-create'),
        ('updatedAt', 'timestamp', 'auto-update'),
    ]

    def is_expired(self):
        if self.status == 'Expired':
            return True
        timestamp = int(time.time())
        if self.endTime and self.endTime < timestamp:
            self.status = 'Expired'
            self.save()
            return True
        return False

    def add_months(self, months):
        timestamp = int(time.time())
        updates = {}
        if self.startTime and self.endTime and self.endTime >= timestamp:
            end_time = add_months_time(self.endTime, months)
            updates['endTime'] = end_time
            updates['status'] = 'Active'
        else:
            end_time = add_months_time(timestamp, months)
            updates['startTime'] = timestamp
            updates['endTime'] = end_time
            updates['status'] = 'Active'
        updated_item = SubscriptionModel.update(self.id, updates)
        self.set_data(updated_item.data)

    @classmethod
    def get_user_subscriptions(cls, user_id):
        result = SubscriptionModel.query('userIdGSI', user_id)
        subs = result['items']
        timestamp = int(time.time())
        for s in subs:
            if s.status == 'Active' and s.endTime and s.endTime < timestamp:
                s.status = 'Expired'
                s.save()
        return subs

    @classmethod
    def create_new(cls, user_id):
        data = {
            'userId': user_id,
            'name': 'New',
            'status': 'Not started',
        }
        return cls.create(data)

    @classmethod
    def make_free_subscription(cls, user):
        start_time = int(time.time())
        end_time = add_days_time(start_time, 7)
        data = {
            'userId': user.id,
            'name': '7-day Free Trial',
            'status': 'Active',
            'appId': None,
            'startTime': start_time,
            'endTime': end_time,
        }
        return cls.create(data)

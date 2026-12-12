from .model import Model
from ..errors import MyError

PAYMENT_STATUSES = ['Pending', 'Paid']

class PaymentModel(Model):
    TableName = 'studio-portal-payments'
    GSIs = {
        'subscriptionIdGSI': 'subscriptionId',
        'checkoutSessionIdGSI': 'checkoutSessionId',
    }
    Fields = [
        ('id', 'str'),
        ('subscriptionId', 'str'),
        ('checkoutSessionId', 'str'),
        ('userId', 'str'),
        ('status', 'enum', PAYMENT_STATUSES),
        ('months', 'int'),
        ('paymentAmount', 'float'),
        ('createdAt', 'timestamp', 'auto-create'),
        ('updatedAt', 'timestamp', 'auto-update'),
    ]

    def change_status(self, status):
        if status not in PAYMENT_STATUSES:
            raise MyError('Invalid payment status: ' + status)
        updated_item = PaymentModel.update(self.id, {'status': status})
        self.set_data(updated_item.data)

    @classmethod
    def get_subscription_payments(cls, sub_id):
        result = cls.query('subscriptionIdGSI', sub_id)
        return result['items']

    @classmethod
    def get_by_checkout_session_id(cls, checkout_session_id):
        return cls.get_by_index('checkoutSessionIdGSI', checkout_session_id)

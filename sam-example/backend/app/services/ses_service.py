import logging
import boto3
from . import config_service
# The app's region (config_service), where its sender identity is verified; not AWS_REGION, which sam local
# sets to us-east-1 when it is run without --region.
from .config_service import REGION

CHARSET = "UTF-8"

def send_email(recipents, subject, body_text, body_html):
    sender = config_service.get('EMAIL_SOURCE')
    if not sender:
        logging.warning("No EMAIL_SOURCE set.")
        return
    client = boto3.client('ses', region_name=REGION)
    client.send_email(
        Destination={
            'ToAddresses': recipents,
        },
        Message={
            'Body': {
                'Html': {
                    'Charset': CHARSET,
                    'Data': body_html,
                },
                'Text': {
                    'Charset': CHARSET,
                    'Data': body_text,
                },
            },
            'Subject': {
                'Charset': CHARSET,
                'Data': subject,
            },
        },
        Source=sender,
    )

import logging
import os
import boto3
from . import config_service

AWS_REGION = os.environ.get('AWS_REGION')       

CHARSET = "UTF-8"

def send_email(recipents, subject, body_text, body_html):
    sender = config_service.get('EMAIL_SOURCE')
    if not sender:
        logging.warning("No EMAIL_SOURCE set.")
        return
    client = boto3.client('ses', region_name=AWS_REGION)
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

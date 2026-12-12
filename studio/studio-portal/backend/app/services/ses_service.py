import boto3

SENDER = "Serverless Django Studio <system@serverlessdjango.com>"

AWS_REGION = "us-east-1"        

CHARSET = "UTF-8"

def send_email(recipents, subject, body_text, body_html):
    client = boto3.client('ses', region_name="us-east-1")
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
        Source=SENDER,
    )

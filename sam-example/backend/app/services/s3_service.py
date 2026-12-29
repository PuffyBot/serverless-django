import logging
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from ..errors import MyError
from .config_service import REGION

# Presigned URLs must use the bucket's regional endpoint and Signature Version 4: the default client signs with
# the global endpoint (which can redirect requests to a new bucket outside us-east-1, and a redirect fails CORS)
# and Signature Version 2 (which buckets made after June 2020 refuse). REGION is the app's region (config_service):
# not AWS_REGION, which sam local sets to us-east-1 when it is run without --region.
# For a bucket name with a '.' (such as <stack>.s3-files-...), boto3 uses path-style URLs on its own, since
# virtual-hosted HTTPS cannot work for it.
S3_CONFIG = Config(signature_version='s3v4', s3={'addressing_style': 'virtual'})

def get_s3_client(role=None):
    if role:
        sts_connection = boto3.client('sts')
        acct_b = sts_connection.assume_role(RoleArn=role, RoleSessionName='cross_acct_lambda')

        ACCESS_KEY = acct_b['Credentials']['AccessKeyId']
        SECRET_KEY = acct_b['Credentials']['SecretAccessKey']
        SESSION_TOKEN = acct_b['Credentials']['SessionToken']

        s3_client = boto3.client(
            's3',
            region_name=REGION,
            config=S3_CONFIG,
            aws_access_key_id=ACCESS_KEY,
            aws_secret_access_key=SECRET_KEY,
            aws_session_token=SESSION_TOKEN,
        )
    else:
        s3_client = boto3.client('s3', region_name=REGION, config=S3_CONFIG)
    return s3_client

def create_presigned_post(bucket_name, object_name,
                          fields=None, conditions=None, expiration=3600,
                          role=None):
    """Generate a presigned URL S3 POST request to upload a file

    :param bucket_name: string
    :param object_name: string
    :param fields: Dictionary of prefilled form fields
    :param conditions: List of conditions to include in the policy
    :param expiration: Time in seconds for the presigned URL to remain valid
    :return: Dictionary with the following keys:
        url: URL to post to
        fields: Dictionary of form fields and values to submit with the POST
    :raises MyError: (502) if the URL cannot be made.
    """

    # Generate a presigned S3 POST URL
    s3_client = get_s3_client(role)
    try:
        response = s3_client.generate_presigned_post(bucket_name,
                                                     object_name,
                                                     Fields=fields,
                                                     Conditions=conditions,
                                                     ExpiresIn=expiration)
    except ClientError as e:
        logging.error(e)
        raise MyError('Cannot make the upload URL', 502)

    # The response contains the presigned URL and required fields
    return response

def create_presigned_url(bucket_name, object_name, expiration=3600, role=None):
    """Generate a presigned URL to share an S3 object

    :param bucket_name: string
    :param object_name: string
    :param expiration: Time in seconds for the presigned URL to remain valid
    :return: Presigned URL as string.
    :raises MyError: (502) if the URL cannot be made.
    """

    # Generate a presigned URL for the S3 object
    s3_client = get_s3_client(role)
    try:
        response = s3_client.generate_presigned_url('get_object',
                                                    Params={'Bucket': bucket_name,
                                                            'Key': object_name},
                                                    ExpiresIn=expiration)
    except ClientError as e:
        logging.error(e)
        raise MyError('Cannot make the download URL', 502)

    # The response contains the presigned URL
    return response

def object_exists(bucket_name, object_name, role=None):
    """True if the object is in the bucket (HeadObject, which needs s3:GetObject), False if it is not."""
    s3_client = get_s3_client(role)
    try:
        s3_client.head_object(Bucket=bucket_name, Key=object_name)
        return True
    except ClientError as e:
        if e.response.get('Error', {}).get('Code') in ('404', 'NoSuchKey', 'NotFound'):
            return False
        logging.error(e)
        raise MyError('Cannot check the uploaded file', 502)

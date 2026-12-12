# SAM CLI application of Serveless Django framework

## Build and deploy
```
sam build
sam deploy
./deploy-frontend.sh
```

## To create the first admin
```
cd backend
python create_admin.py --email admin@example.com --username admin # replace with what you want
```

## Push to Git S3 bucket
If you want to use dev box to do AI code, you can run the script to push your repo to S3
```
python get-push-s3.py
```

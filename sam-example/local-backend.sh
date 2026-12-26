#!/usr/bin/env bash
# Run the backend locally (sam local start-api) with the deployed Lambda's environment variables.
#
# `sam local` cannot work out values the template builds from the stack, such as S3_FILES_BUCKET (made from
# AWS::StackName and AWS::StackId, which sam local fills with placeholders). So this script reads the
# environment variables of the deployed MyAppFunction, writes them to .env.json, and starts the API with them.
#
# Usage (from anywhere):
#   ./local-backend.sh [aws-profile]
#
# The profile can also come from AWS_PROFILE. Override the stack/region with STACK_NAME / AWS_REGION
# (defaults match samconfig.toml), and the port with PORT (default 3000).
# Requires the SAM stack to be deployed first (`sam build && sam deploy`).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STACK_NAME="${STACK_NAME:-sam-example}"
REGION="${AWS_REGION:-us-west-2}"
PROFILE="${1:-${AWS_PROFILE:-}}"
PORT="${PORT:-3000}"
FUNCTION_ID="MyAppFunction"   # the function's logical id in template.yaml, and its output's key
ENV_FILE="$SCRIPT_DIR/.env.json"

aws_args=(--region "$REGION")
if [[ -n "$PROFILE" ]]; then
  aws_args+=(--profile "$PROFILE")
fi

for cmd in aws sam python3; do
  command -v "$cmd" >/dev/null || { echo "Error: '$cmd' not found on PATH." >&2; exit 1; }
done

stack_output() {
  aws cloudformation describe-stacks "${aws_args[@]}" --stack-name "$STACK_NAME" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}

ACCOUNT="$(aws sts get-caller-identity "${aws_args[@]}" --query Account --output text)"
echo "==> Account $ACCOUNT, region $REGION, stack $STACK_NAME${PROFILE:+, profile $PROFILE}"

FUNCTION_ARN="$(stack_output "$FUNCTION_ID")"
if [[ -z "$FUNCTION_ARN" || "$FUNCTION_ARN" == "None" ]]; then
  echo "Error: stack '$STACK_NAME' has no $FUNCTION_ID output." >&2
  echo "       Run 'sam build && sam deploy' first." >&2
  exit 1
fi
echo "==> Function $FUNCTION_ARN"

echo "==> Writing $ENV_FILE"
ENV_VARS="$(aws lambda get-function-configuration "${aws_args[@]}" --function-name "$FUNCTION_ARN" \
  --query 'Environment.Variables' --output json)"
# The values can be secrets: .env.json is in .gitignore, and only this user may read it.
umask 077
ENV_VARS="$ENV_VARS" python3 -c '
import json, os, sys
variables = json.loads(os.environ["ENV_VARS"]) or {}   # null when the function has no variables
json.dump({sys.argv[1]: variables}, open(sys.argv[2], "w"), indent=2)
print("    " + (", ".join(sorted(variables)) or "(no variables)"))
' "$FUNCTION_ID" "$ENV_FILE"

cd "$SCRIPT_DIR"
if [[ ! -f .aws-sam/build/template.yaml ]]; then
  echo "==> No build yet: running sam build"
  sam build
fi

# --region also sets AWS_REGION inside the function's container, which the backend uses (for example for S3's
# regional presigned URLs); --profile gives the container that profile's credentials.
sam_args=(--port "$PORT" --env-vars "$ENV_FILE" --region "$REGION")
if [[ -n "$PROFILE" ]]; then
  sam_args+=(--profile "$PROFILE")
fi
echo "==> sam local start-api ${sam_args[*]}"
exec sam local start-api "${sam_args[@]}"

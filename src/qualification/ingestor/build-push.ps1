# Build and push Docker image for price ingestor

# Prerequisites:
# - AWS CLI configured with safetrade profile
# - ECR repository created
# - Docker installed

$REGION = "us-east-1"
$ACCOUNT_ID = (aws sts get-caller-identity --profile safetrade --query Account --output text)
$STACK_NAME = "safetrade"
$IMAGE_NAME = "$STACK_NAME-price-ingestor"
$ECR_REPO = "$ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com/$IMAGE_NAME"

# Create ECR repository if doesn't exist
aws ecr describe-repositories --repository-names $IMAGE_NAME --region $REGION --profile safetrade 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Creating ECR repository..."
    aws ecr create-repository --repository-name $IMAGE_NAME --region $REGION --profile safetrade
}

# Login to ECR
Write-Host "Logging in to ECR..."
aws ecr get-login-password --region $REGION --profile safetrade | docker login --username AWS --password-stdin $ECR_REPO

# Build image
Write-Host "Building Docker image..."
docker build -t $IMAGE_NAME .

# Tag image
Write-Host "Tagging image..."
docker tag "${IMAGE_NAME}:latest" "${ECR_REPO}:latest"

# Push image
Write-Host "Pushing image to ECR..."
docker push "${ECR_REPO}:latest"

Write-Host "Image pushed successfully: ${ECR_REPO}:latest"

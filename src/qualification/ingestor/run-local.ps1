# Script para correr el ingestor localmente con Docker
# Usa credenciales AWS del perfil safetrade

Write-Host "Building Docker image..." -ForegroundColor Green
docker build -t safetrade-ingestor .

Write-Host "`nRunning ingestor container..." -ForegroundColor Green
Write-Host "Presiona Ctrl+C para detener`n" -ForegroundColor Yellow

# Obtener credenciales AWS del perfil safetrade
$env:AWS_PROFILE = "safetrade"
$accessKey = aws configure get aws_access_key_id --profile safetrade
$secretKey = aws configure get aws_secret_access_key --profile safetrade

docker run --rm -it `
  --name safetrade-ingestor `
  -e LIVE_RATES_API_KEY=T6jGvaWKr9fWfwC5OCDgY `
  -e LIVE_RATES_WS_URL=https://wss.live-rates.com/ `
  -e REDIS_HOST=saf-re-181xg8g04v05j.ktpilx.0001.use1.cache.amazonaws.com `
  -e REDIS_PORT=6379 `
  -e REDIS_DB=0 `
  -e SQS_QUEUE_URL=https://sqs.us-east-1.amazonaws.com/355202574237/safetrade-trade-qualification-events `
  -e AWS_REGION=us-east-1 `
  -e AWS_ACCESS_KEY_ID=$accessKey `
  -e AWS_SECRET_ACCESS_KEY=$secretKey `
  safetrade-ingestor

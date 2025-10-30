
# CRUD Lambda + API Gateway + PostgreSQL (SAM)

## Despliegue rápido
```bash
sam build
sam deploy --guided
# Pega el ARN de tu Secret (formato JSON):
# {"host":"proxy-or-db-endpoint.rds.amazonaws.com","port":5432,"dbname":"mi_db","username":"app_user","password":"***"}
```

## Endpoints
- `GET /users` `POST /users` `GET/PUT/DELETE /users/{id}`
- `GET /trade-updates` `POST /trade-updates` `GET/PUT/DELETE /trade-updates/{id}`

## Notas
- Recomendado usar **RDS Proxy**.
- La Lambda usa `secretsmanager:GetSecretValue` para leer credenciales.
- Ajusta VPC/Security Groups si tu DB está en subred privada.

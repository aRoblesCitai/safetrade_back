
# Configuración de Ambientes - Acceso a Base de Datos

## 🔧 Ambiente de Desarrollo (Actual)

**Configuración:**
- `PubliclyAccessible: true` → DB tiene IP pública
- Security Group permite tu IP: `187.190.194.39/32`
- Acceso directo desde pgAdmin ✅

**Deploy:**
```powershell
sam build
sam deploy --config-file samconfig.toml --config-env default --profile safetrade
```

## 🔒 Ambiente de Producción

**Configuración:**
- `PubliclyAccessible: false` → DB SIN IP pública
- Security Group solo permite Lambdas (NO tu IP)
- Acceso directo desde pgAdmin bloqueado ❌

**Deploy:**
```powershell
sam build
sam deploy --config-file samconfig-prod.toml --config-env prod --profile safetrade
```

## 📝 Cambios Implementados

### template.yaml
1. **Nuevo parámetro Environment:**
   - Valores permitidos: `dev` | `prod`
   - Default: `dev`

2. **Condición IsDevEnvironment:**
   ```yaml
   Conditions:
     IsDevEnvironment: !Equals [!Ref Environment, dev]
   ```

3. **DB PubliclyAccessible condicional:**
   ```yaml
   PubliclyAccessible: !If [IsDevEnvironment, true, false]
   ```

4. **Security Group condicional:**
   - Lambda access: Siempre permitido ✅
   - IP personal: Solo en `dev` ✅

### samconfig.toml
- Agregado `Environment="dev"` a `parameter_overrides`

### samconfig-prod.toml (nuevo)
- Configuración separada para producción
- `Environment="prod"`

## 🔐 Acceso a DB en Producción

Cuando despliegues a producción (`Environment=prod`), necesitarás una de estas opciones para conectarte:

### Opción 1: AWS Systems Manager Session Manager (RECOMENDADO)
```powershell
# Crear EC2 bastion (una vez)
# Conectar via Session Manager (sin SSH)
# Port forwarding: localhost:5432 -> RDS:5432
```

### Opción 2: VPN Cliente AWS
- Client VPN Endpoint conectado a la VPC
- Acceso seguro como si estuvieras dentro de la VPC

### Opción 3: Bastion Host tradicional
```powershell
# SSH tunnel
ssh -i key.pem -L 5432:safetrade-db.xxx.rds.amazonaws.com:5432 ec2-user@bastion-ip
```

## ⚠️ Importante

- En **dev**: Acceso directo OK para desarrollo rápido
- En **prod**: Sin acceso público → Mejor seguridad
- Las Lambdas funcionan en ambos casos (están en VPC)

## 🚀 Workflow Recomendado

1. **Desarrollo local**: `sam deploy` (dev, acceso directo)
2. **Testing en dev**: Verificar cambios con pgAdmin
3. **Deploy a prod**: `sam deploy --config-file samconfig-prod.toml --config-env prod`
4. **Acceso a prod DB**: Usar Session Manager o VPN

# ¿Quién devuelve estos errores? Errores por endpoint de un ALB

Código y guía paso a paso del artículo sobre cómo ver **qué ruta devuelve cada error** detrás de un
**Application Load Balancer** de **EKS Auto Mode**. Usa los logs de acceso del ALB, **Athena** y **Amazon Managed
Grafana**, sin agentes, sin ingesta y sin otra base de datos.

- Artículo: `<URL-DEL-ARTÍCULO>`

![Cómo se consultan los errores por endpoint de un ALB](docs/arquitectura.excalidraw.png)

## Por qué hace falta

| Fuente | Qué dice | Qué no dice |
|---|---|---|
| CloudWatch `AWS/ApplicationELB` | Cuántos 5XX hay por minuto, por ALB y por target group | La ruta. Los 502, 503 y 504 que genera el ALB no tienen target group |
| Logs de la aplicación | Los errores que la aplicación devolvió | Los 504 que corta el ALB: la aplicación nunca llegó a responder |
| **Logs de acceso del ALB + Athena** | Host, ruta, código del ALB y de la aplicación, y tiempos de cada pedido | El tiempo real: llegan cada 5 minutos |

## El resultado

Las métricas de CloudWatch dicen cuántos errores hay:

![Dashboard de métricas del ALB](docs/dashboard-metricas.png)

El dashboard de Athena dice de qué ruta vienen y quién los genera, el ALB o la aplicación (hosts y rutas ocultos):

![Dashboard de errores por endpoint](docs/dashboard-endpoints.png)

## Estructura

```
alb-errores-por-endpoint/
├── manifests/
│   └── ingressclass-alb-public.yaml  # IngressClassParams con los logs y el idle timeout
├── terraform/
│   ├── main.tf                       # buckets, tabla de Glue, workgroup de Athena y rol de lectura
│   ├── grafana.tf                    # data source de Athena y dashboard (opcional)
│   ├── variables.tf · outputs.tf
│   └── terraform.tfvars.example
├── grafana/
│   ├── dashboard.py                  # genera el dashboard
│   └── alb-endpoints.json
├── queries/
│   └── consultas.sql                 # 504 por endpoint, rutas lentas y control contra CloudWatch
└── docs/                             # diagrama (Excalidraw) y capturas
```

## Requisitos

- Un clúster de **EKS Auto Mode** con un Ingress de clase ALB. Con el AWS Load Balancer Controller, los mismos
  atributos van en la anotación `alb.ingress.kubernetes.io/load-balancer-attributes`
  ([documentación](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/ingress/annotations/)).
- **Amazon Managed Grafana** (probado en la versión 13.2), o un Grafana propio con el plugin de Athena.
- Terraform 1.6 o posterior, AWS CLI y `kubectl`.

## Pasos

**1. Infraestructura de AWS**, en la cuenta del ALB y sin la parte de Grafana:

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # completar región, primer día y rol de Grafana
terraform init
terraform apply -var grafana_url=
terraform output
```

Resultado esperado: el bucket de logs, el bucket de resultados, la base `alb_logs` con la tabla `access`, el
workgroup `grafana` y el rol de lectura.

**2. Logs del ALB.** Completar `<LOGS_BUCKET>` en el manifiesto con el output `logs_bucket` y aplicarlo con la
misma herramienta que gestiona las IngressClass del clúster (Terraform, Helm o GitOps):

```bash
kubectl --context <cluster> apply -f ../manifests/ingressclass-alb-public.yaml
aws elbv2 describe-load-balancer-attributes --load-balancer-arn <arn-del-alb> \
  --query "Attributes[?contains(Key,'logs.s3') || contains(Key,'idle')]"
```

Resultado esperado: `access_logs.s3.enabled` en `true` y, unos 5 minutos después, archivos `.gz` en
`s3://<LOGS_BUCKET>/access/AWSLogs/<cuenta>/elasticloadbalancing/<región>/`.

**3. Catálogo de plugins de Managed Grafana.** Viene apagado. La configuración se reemplaza entera: leer la actual
y mandar todo junto
([documentación](https://docs.aws.amazon.com/grafana/latest/userguide/AMG-configure-workspace.html)):

```bash
aws grafana describe-workspace-configuration --workspace-id <workspace>
aws grafana update-workspace-configuration --workspace-id <workspace> \
  --configuration '{"plugins": {"pluginAdminEnabled": true}, "unifiedAlerting": {"enabled": true}}'
```

Resultado esperado: el workspace pasa a `UPDATING` y vuelve a `ACTIVE`. En la prueba tardó unos 10 minutos.

**4. Plugin de Athena**, desde *Administration → Plugins* o con un token de service account Admin:

```bash
curl -X POST -H "Authorization: Bearer $GRAFANA_TOKEN" -H "Content-Type: application/json" -d '{}' \
  "$GRAFANA_URL/api/plugins/grafana-athena-datasource/install"
```

**5. Permiso para asumir el rol.** Si Grafana está en otra cuenta, el rol del workspace necesita
`sts:AssumeRole` sobre el output `grafana_role_arn`. Managed Grafana solo arma permisos en su propia cuenta:

```bash
aws iam put-role-policy --role-name <rol-del-workspace> --policy-name assume-athena \
  --policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"sts:AssumeRole","Resource":"<grafana_role_arn>"}]}'
```

**6. Data source y dashboard:**

```bash
export TF_VAR_grafana_auth=<token>   # no guardarlo en el tfvars
terraform apply
```

Resultado esperado: el data source "Athena demo" responde *Data source is working* en *Save & test*, y el
dashboard "ALB: endpoints" muestra datos. Los logs atrasan unos 5 minutos.

**7. Control contra CloudWatch.** Correr la consulta 3 de [`queries/consultas.sql`](queries/consultas.sql) para un
día completo y compararla con `HTTPCode_ELB_504_Count` y `RequestCount` del mismo día.

## Qué validar

| Pregunta | Pasa si |
|---|---|
| ¿La regex calza con los logs? | `count_if(elb_status_code IS NULL)` da 0 en un día |
| ¿Los 504 son los mismos? | Los 504 de Athena coinciden con `HTTPCode_ELB_504_Count` del mismo día UTC |
| ¿Los pedidos son los mismos? | `pedidos - sin_target` da cerca de `RequestCount`, que no cuenta los pedidos rechazados antes de elegir un target ([métricas del ALB](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-cloudwatch-metrics.html)) |
| ¿Se filtra por día? | En el inspector de Grafana, el SQL lleva `day BETWEEN '…' AND '…'`, y Athena lee uno o dos días |

## Costos

- **Athena:** USD 5 por TB leído, con un mínimo de 10 MB por consulta
  ([precios](https://aws.amazon.com/athena/pricing/)). Lee los `.gz` comprimidos y el texto no se puede leer por
  columnas, así que cada consulta lee todos los archivos de los días del rango.
- **El riesgo es el refresco automático.** Cinco paneles que se refrescan cada minuto sobre una semana de logs leen
  miles de veces lo mismo. El dashboard viene sin refresco, y el workgroup corta cualquier consulta de más de 10 GB.
- **S3:** el almacenamiento de los logs y de los resultados, con expiración.

## Trampas que encontramos

1. **Un `kubectl patch` no dura.** Si el IngressClassParams lo aplica una herramienta de IaC o GitOps, el
   próximo apply borra el atributo parchado y el ALB deja de escribir logs sin avisar. Los atributos van en el
   manifiesto de origen.
2. **El bucket de logs solo admite SSE-S3**, no SSE-KMS
   ([documentación](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/enable-access-logging.html)).
3. **`AmazonGrafanaAthenaAccess` no incluye los datos**: hay que dar lectura del bucket de logs aparte. Además,
   solo funciona con workgroups etiquetados `GrafanaDataSource: true` y con resultados en buckets
   `grafana-athena-query-results-*` ([requisitos](https://docs.aws.amazon.com/grafana/latest/userguide/Athena-prereq.html)).
4. **Sin filtro por `day`, Athena lee todo el bucket.** En Grafana, el filtro sale de
   `$__rawTimeFrom('yyyy/MM/dd')` y `$__rawTimeTo('yyyy/MM/dd')`
   ([macros del plugin](https://grafana.com/docs/plugins/grafana-athena-datasource/latest/query-editor/)).
5. **Un 504 del ALB tiene `target_status_code = '-'` y `target_processing_time = -1`**. Para la latencia hay que
   filtrar `target_processing_time >= 0`, o esos pedidos tiran el percentil para abajo.
6. **HTTP/2 figura como `h2`.** Si se filtra `type IN ('http', 'https')`, se pierde ese tráfico. Conviene excluir
   solo `ws` y `wss`.
7. **Los archivos de un día traen los últimos minutos del día anterior.** Para comparar con CloudWatch, filtrar por
   `time` y leer dos particiones.
8. **Subir el idle timeout no arregla un endpoint que no termina.** Solo salva los pedidos que terminan apenas
   después del límite, y el keep-alive de la aplicación tiene que quedar por encima del timeout, o aparecen 502
   ([idle timeout](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-load-balancer-attributes.html#connection-idle-timeout)).

## Limpieza

```bash
terraform destroy   # antes, vaciar los dos buckets: aws s3 rm s3://<bucket> --recursive
```

Volver los atributos del IngressClassParams a `false` antes de borrar el bucket de logs, o el ALB sigue
intentando escribir.

## Fuentes

- [Logs de acceso del ALB](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-access-logs.html)
  y [política del bucket](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/enable-access-logging.html)
- [Tabla de Athena para ALB con partition projection](https://docs.aws.amazon.com/athena/latest/ug/create-alb-access-logs-table-partition-projection.html)
- [IngressClassParams de EKS Auto Mode](https://docs.aws.amazon.com/eks/latest/userguide/auto-configure-alb.html)
- [Athena en Managed Grafana](https://docs.aws.amazon.com/grafana/latest/userguide/AWS-Athena.html) y
  [plugins](https://docs.aws.amazon.com/grafana/latest/userguide/grafana-plugins.html)
- [Precios de Athena](https://aws.amazon.com/athena/pricing/)

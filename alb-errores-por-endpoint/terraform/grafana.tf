# Data source de Athena y dashboard en Grafana. Requiere el plugin grafana-athena-datasource instalado
# (ver el README). Con grafana_url vacía no se crea nada.
provider "grafana" {
  url  = var.grafana_url != "" ? var.grafana_url : "http://localhost"
  auth = var.grafana_auth
}

locals {
  grafana = var.grafana_url != "" ? 1 : 0
}

resource "grafana_data_source" "athena" {
  count = local.grafana
  type  = "grafana-athena-datasource"
  name  = "Athena ${var.name}"

  # authType default: credenciales del propio Grafana (en Amazon Managed Grafana, el rol del workspace),
  # que asumen el rol de esta cuenta.
  json_data_encoded = jsonencode({
    authType      = "default"
    defaultRegion = var.region
    assumeRoleArn = aws_iam_role.grafana.arn
    catalog       = "AwsDataCatalog"
    database      = aws_glue_catalog_database.alb_logs.name
    workgroup     = aws_athena_workgroup.grafana.name
  })
}

resource "grafana_dashboard" "endpoints" {
  count       = local.grafana
  config_json = file("${path.module}/../grafana/alb-endpoints.json")
  overwrite   = true
}

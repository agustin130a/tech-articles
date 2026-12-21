output "logs_bucket" {
  description = "Bucket para access_logs.s3.bucket y connection_logs.s3.bucket del IngressClassParams."
  value       = aws_s3_bucket.logs.id
}

output "grafana_role_arn" {
  description = "Rol que asume el data source de Athena (Assume Role ARN)."
  value       = aws_iam_role.grafana.arn
}

output "athena" {
  description = "Workgroup, base y tabla para el data source y la consola de Athena."
  value = {
    workgroup = aws_athena_workgroup.grafana.name
    database  = aws_glue_catalog_database.alb_logs.name
    table     = aws_glue_catalog_table.access.name
  }
}

variable "region" {
  description = "Región del ALB. El bucket de logs tiene que estar en la misma región."
  type        = string
}

variable "name" {
  description = "Prefijo de los nombres (buckets, rol, data source)."
  type        = string
  default     = "demo"
}

variable "logs_retention_days" {
  description = "Días que se guardan los logs del ALB."
  type        = number
  default     = 30
}

variable "results_retention_days" {
  description = "Días que se guardan los resultados de las consultas de Athena."
  type        = number
  default     = 7
}

variable "projection_start" {
  description = "Primer día con logs (yyyy/MM/dd). Athena no proyecta particiones anteriores."
  type        = string
}

variable "bytes_scanned_cutoff_per_query" {
  description = "Tope de bytes que puede leer una consulta del workgroup (mínimo 10 MB)."
  type        = number
  default     = 10737418240 # 10 GB
}

variable "grafana_principal_arn" {
  description = "ARN del rol con el que corre Grafana (en Amazon Managed Grafana, el rol del workspace). Puede ser de otra cuenta."
  type        = string
}

variable "grafana_url" {
  description = "URL de Grafana. Vacía: no se crean el data source ni el dashboard."
  type        = string
  default     = ""
}

variable "grafana_auth" {
  description = "Token de una service account Admin de Grafana. Pasarlo con TF_VAR_grafana_auth, nunca en el tfvars."
  type        = string
  default     = ""
  sensitive   = true
}

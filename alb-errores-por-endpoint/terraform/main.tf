# Logs de acceso de un ALB consultados con Athena desde Grafana:
# - bucket de logs (lo escribe el ALB) y bucket de resultados de Athena
# - base y tabla de Glue con partition projection por día
# - workgroup de Athena con tope de bytes por consulta
# - rol que asume Grafana para consultar
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    grafana = {
      source  = "grafana/grafana"
      version = "~> 4.0"
    }
  }
}

provider "aws" {
  region = var.region
}

data "aws_caller_identity" "current" {}

locals {
  account_id  = data.aws_caller_identity.current.account_id
  logs_bucket = "${var.name}-alb-logs-${local.account_id}"
  # La política administrada AmazonGrafanaAthenaAccess solo da acceso a buckets con este prefijo.
  results_bucket = "grafana-athena-query-results-${var.name}-${local.account_id}"
  # El ALB escribe en <prefijo>/AWSLogs/<cuenta>/elasticloadbalancing/<región>/yyyy/MM/dd/
  logs_location = "s3://${local.logs_bucket}/access/AWSLogs/${local.account_id}/elasticloadbalancing/${var.region}"
}

# --- Bucket de logs del ALB ----------------------------------------------------------------------
resource "aws_s3_bucket" "logs" {
  bucket = local.logs_bucket
}

resource "aws_s3_bucket_public_access_block" "logs" {
  bucket                  = aws_s3_bucket.logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# El ALB solo puede escribir en buckets con SSE-S3: SSE-KMS no está soportado.
resource "aws_s3_bucket_server_side_encryption_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id
  rule {
    id     = "expirar-logs"
    status = "Enabled"
    filter {}
    expiration {
      days = var.logs_retention_days
    }
  }
}

resource "aws_s3_bucket_policy" "logs" {
  bucket = aws_s3_bucket.logs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "EntregaDeLogsDelAlb"
        Effect    = "Allow"
        Principal = { Service = "logdelivery.elasticloadbalancing.amazonaws.com" }
        Action    = "s3:PutObject"
        Resource = [
          "${aws_s3_bucket.logs.arn}/access/AWSLogs/${local.account_id}/*",
          "${aws_s3_bucket.logs.arn}/connection/AWSLogs/${local.account_id}/*",
        ]
      },
      {
        Sid       = "SoloHttps"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.logs.arn, "${aws_s3_bucket.logs.arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
    ]
  })
}

# --- Bucket de resultados de Athena --------------------------------------------------------------
resource "aws_s3_bucket" "results" {
  bucket = local.results_bucket
}

resource "aws_s3_bucket_public_access_block" "results" {
  bucket                  = aws_s3_bucket.results.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "results" {
  bucket = aws_s3_bucket.results.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "results" {
  bucket = aws_s3_bucket.results.id
  rule {
    id     = "expirar-resultados"
    status = "Enabled"
    filter {}
    expiration {
      days = var.results_retention_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

# --- Tabla de Glue -------------------------------------------------------------------------------
resource "aws_glue_catalog_database" "alb_logs" {
  name = "alb_logs"
}

# Columnas y regex de la plantilla de AWS para ALB con partition projection:
# https://docs.aws.amazon.com/athena/latest/ug/create-alb-access-logs-table-partition-projection.html
# Las particiones por día se calculan a partir de la consulta: sin crawler ni MSCK REPAIR.
resource "aws_glue_catalog_table" "access" {
  name          = "access"
  database_name = aws_glue_catalog_database.alb_logs.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    EXTERNAL                       = "TRUE"
    "projection.enabled"           = "true"
    "projection.day.type"          = "date"
    "projection.day.range"         = "${var.projection_start},NOW"
    "projection.day.format"        = "yyyy/MM/dd"
    "projection.day.interval"      = "1"
    "projection.day.interval.unit" = "DAYS"
    "storage.location.template"    = "${local.logs_location}/$${day}"
  }

  partition_keys {
    name = "day"
    type = "string"
  }

  storage_descriptor {
    location      = "${local.logs_location}/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.serde2.RegexSerDe"
      parameters = {
        "serialization.format" = "1"
        "input.regex"          = "([^ ]*) ([^ ]*) ([^ ]*) ([^ ]*):([0-9]*) ([^ ]*)[:-]([0-9]*) ([-.0-9]*) ([-.0-9]*) ([-.0-9]*) (|[-0-9]*) (-|[-0-9]*) ([-0-9]*) ([-0-9]*) \"([^ ]*) (.*) (- |[^ ]*)\" \"([^\"]*)\" ([A-Z0-9-_]+) ([A-Za-z0-9.-]*) ([^ ]*) \"([^\"]*)\" \"([^\"]*)\" \"([^\"]*)\" ([-.0-9]*) ([^ ]*) \"([^\"]*)\" \"([^\"]*)\" \"([^ ]*)\" \"([^\\s]+?)\" \"([^\\s]+)\" \"([^ ]*)\" \"([^ ]*)\" ?([^ ]*)?(?: \"([^\"]*)\" \"([^\"]*)\" \"([^\"]*)\")?(?: ([^ ]*))? ?( .*)?"
      }
    }

    dynamic "columns" {
      for_each = local.columns
      content {
        name = columns.value[0]
        type = columns.value[1]
      }
    }
  }
}

locals {
  columns = [
    ["type", "string"], ["time", "string"], ["elb", "string"], ["client_ip", "string"], ["client_port", "int"],
    ["target_ip", "string"], ["target_port", "int"], ["request_processing_time", "double"],
    ["target_processing_time", "double"], ["response_processing_time", "double"], ["elb_status_code", "int"],
    ["target_status_code", "string"], ["received_bytes", "bigint"], ["sent_bytes", "bigint"],
    ["request_verb", "string"], ["request_url", "string"], ["request_proto", "string"], ["user_agent", "string"],
    ["ssl_cipher", "string"], ["ssl_protocol", "string"], ["target_group_arn", "string"], ["trace_id", "string"],
    ["domain_name", "string"], ["chosen_cert_arn", "string"], ["matched_rule_priority", "string"],
    ["request_creation_time", "string"], ["actions_executed", "string"], ["redirect_url", "string"],
    ["lambda_error_reason", "string"], ["target_port_list", "string"], ["target_status_code_list", "string"],
    ["classification", "string"], ["classification_reason", "string"], ["conn_trace_id", "string"],
    ["transformed_host", "string"], ["transformed_uri", "string"], ["request_transform_status", "string"],
    ["ip_address", "string"],
  ]
}

# --- Workgroup de Athena -------------------------------------------------------------------------
resource "aws_athena_workgroup" "grafana" {
  name = "grafana"

  configuration {
    # La configuración del workgroup se impone a la del cliente (Grafana, consola o CLI).
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = var.bytes_scanned_cutoff_per_query

    result_configuration {
      output_location = "s3://${aws_s3_bucket.results.id}/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }

  # Condición de la política administrada AmazonGrafanaAthenaAccess.
  tags = {
    GrafanaDataSource = "true"
  }
}

# --- Rol que asume Grafana -----------------------------------------------------------------------
resource "aws_iam_role" "grafana" {
  name        = "${var.name}-grafana-athena"
  description = "Grafana: consultas de Athena sobre los logs del ALB"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = var.grafana_principal_arn }
      Action    = "sts:AssumeRole"
    }]
  })
}

# Athena sobre workgroups etiquetados, lectura de Glue y escritura en grafana-athena-query-results-*.
resource "aws_iam_role_policy_attachment" "athena" {
  role       = aws_iam_role.grafana.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonGrafanaAthenaAccess"
}

# La política administrada no incluye los datos que se consultan: lectura del bucket de logs.
resource "aws_iam_role_policy" "logs" {
  name = "leer-logs-alb"
  role = aws_iam_role.grafana.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.logs.arn}/access/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:GetBucketLocation"]
        Resource = aws_s3_bucket.logs.arn
      },
    ]
  })
}

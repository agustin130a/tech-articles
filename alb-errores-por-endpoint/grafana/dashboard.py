#!/usr/bin/env python3
"""Genera el dashboard "ALB: endpoints" (Athena sobre los logs de acceso del ALB).

Salida: alb-endpoints.json, en esta carpeta. Sin refresco automático: cada panel es una consulta a Athena que lee
todos los días del rango.
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "alb-endpoints.json"
DS = {"type": "grafana-athena-datasource", "uid": "${datasource}"}

# Filtro común: partición por día (lo que limita el escaneo) y rango exacto del panel.
WHERE = ("day BETWEEN $__rawTimeFrom('yyyy/MM/dd') AND $__rawTimeTo('yyyy/MM/dd')\n"
         "  AND from_iso8601_timestamp(time) BETWEEN $__timeFrom() AND $__timeTo()\n"
         "  AND domain_name LIKE '${host}'")
# Ruta con los IDs normalizados (UUID, hex largo, números y tokens largos) para agrupar /orders/123 y /orders/456.
RUTA = ("coalesce(regexp_replace(url_extract_path(request_url), "
        "'/(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{24,}|[0-9]+"
        "|(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{20,})(?=/|$)', '/{id}'), '-')")
TABLA = "access"  # base alb_logs, ver ../terraform/main.tf

Q_5XX_RUTA = f"""SELECT domain_name AS host, request_verb AS metodo, {RUTA} AS ruta,
  count_if(elb_status_code = 504 AND target_status_code = '-') AS alb_504,
  count_if(elb_status_code <> 504 AND target_status_code = '-') AS alb_otros,
  count_if(target_status_code LIKE '5%') AS app_5xx,
  count(*) AS total,
  max(time) AS ultimo
FROM {TABLA}
WHERE {WHERE}
  AND elb_status_code >= 500
GROUP BY 1, 2, 3
ORDER BY total DESC
LIMIT 50"""

Q_5XX_TIEMPO = f"""SELECT $__timeGroup(from_iso8601_timestamp(time), '$__interval') AS time,
  count_if(elb_status_code = 504 AND target_status_code = '-') AS "504 del ALB",
  count_if(elb_status_code <> 504 AND target_status_code = '-') AS "otros 5XX del ALB",
  count_if(target_status_code LIKE '5%') AS "5XX de las aplicaciones"
FROM {TABLA}
WHERE {WHERE}
  AND elb_status_code >= 500
GROUP BY 1
ORDER BY 1"""

Q_LENTAS = f"""SELECT domain_name AS host, request_verb AS metodo, {RUTA} AS ruta,
  count(*) AS pedidos,
  approx_percentile(target_processing_time, 0.5) AS p50,
  approx_percentile(target_processing_time, 0.95) AS p95,
  max(target_processing_time) AS maximo
FROM {TABLA}
WHERE {WHERE}
  AND type NOT IN ('ws', 'wss')
  AND target_processing_time >= 0
GROUP BY 1, 2, 3
HAVING count(*) >= 20
ORDER BY p95 DESC
LIMIT 30"""

Q_EMPRESA = f"""SELECT url_extract_parameter(request_url, 'company_id') AS company_id, {RUTA} AS ruta,
  count(*) AS errores
FROM {TABLA}
WHERE {WHERE}
  AND elb_status_code >= 500
  AND url_extract_parameter(request_url, 'company_id') IS NOT NULL
GROUP BY 1, 2
ORDER BY errores DESC
LIMIT 30"""

TEXTO = """Consultas a **Athena** sobre los logs de acceso del ALB (tabla `alb_logs.access`, workgroup `grafana`).

- Los logs llegan cada 5 minutos: los últimos minutos pueden faltar.
- **ALB 504**: el balanceador cortó el pedido al cumplirse el idle timeout (120 s); la aplicación nunca respondió y no queda en sus logs.
- Cada panel lee todos los días del rango. El dashboard no se refresca solo: usar rangos cortos.
- Las cantidades por minuto están en las métricas de CloudWatch del ALB."""


def target(sql, fmt):
    # format: 0 = serie de tiempo, 1 = tabla (sqlds)
    return [{"refId": "A", "datasource": DS, "rawSQL": sql, "format": fmt, "connectionArgs": {
        "region": "__default", "catalog": "__default", "database": "__default", "resultReuseEnabled": False}}]


def seconds(name):
    return {"matcher": {"id": "byName", "options": name}, "properties": [
        {"id": "unit", "value": "s"}, {"id": "decimals", "value": 1}]}


def rename(name, label):
    return {"matcher": {"id": "byName", "options": name}, "properties": [{"id": "displayName", "value": label}]}


panels = [
    {"id": 1, "type": "text", "title": "", "gridPos": {"x": 0, "y": 0, "w": 24, "h": 5},
     "options": {"mode": "markdown", "content": TEXTO}},
    {"id": 2, "type": "timeseries", "title": "5XX por origen", "datasource": DS,
     "gridPos": {"x": 0, "y": 5, "w": 24, "h": 8}, "interval": "5m", "maxDataPoints": 200,
     "targets": target(Q_5XX_TIEMPO, 0),
     "fieldConfig": {"defaults": {"unit": "short", "custom": {"drawStyle": "bars", "fillOpacity": 80,
                                                              "stacking": {"mode": "normal"}}}, "overrides": []},
     "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}}},
    {"id": 3, "type": "table", "title": "5XX por endpoint", "datasource": DS,
     "description": "ALB 504: corte por idle timeout. ALB otros: 502/503 sin respuesta de la aplicación. "
                    "App 5XX: la aplicación respondió con error.",
     "gridPos": {"x": 0, "y": 13, "w": 24, "h": 11}, "targets": target(Q_5XX_RUTA, 1),
     "fieldConfig": {"defaults": {}, "overrides": [
         rename("metodo", "método"), rename("alb_504", "ALB 504"), rename("alb_otros", "ALB otros"),
         rename("app_5xx", "App 5XX"), rename("ultimo", "último")]},
     "options": {"showHeader": True, "sortBy": [{"displayName": "total", "desc": True}]}},
    {"id": 4, "type": "table", "title": "Rutas más lentas (p95, mínimo 20 pedidos)", "datasource": DS,
     "description": "Tiempo de respuesta de la aplicación (target_processing_time). Excluye websockets y los pedidos "
                    "que cortó el ALB (sin tiempo de la aplicación).",
     "gridPos": {"x": 0, "y": 24, "w": 15, "h": 11}, "targets": target(Q_LENTAS, 1),
     "fieldConfig": {"defaults": {}, "overrides": [
         rename("metodo", "método"), seconds("p50"), seconds("p95"), seconds("maximo"),
         rename("maximo", "máximo")]},
     "options": {"showHeader": True}},
    {"id": 5, "type": "table", "title": "5XX por empresa (company_id)", "datasource": DS,
     "description": "Solo pedidos con company_id en el query string.",
     "gridPos": {"x": 15, "y": 24, "w": 9, "h": 11}, "targets": target(Q_EMPRESA, 1),
     "fieldConfig": {"defaults": {}, "overrides": []}, "options": {"showHeader": True}},
]

dashboard = {
    "uid": "alb-endpoints",
    "title": "ALB: endpoints",
    "tags": ["alb", "athena"],
    "timezone": "browser",
    "schemaVersion": 39,
    "editable": True,
    "refresh": "",
    "time": {"from": "now-24h", "to": "now"},
    "timepicker": {"refresh_intervals": []},
    "templating": {"list": [
        {"name": "datasource", "label": "Data source", "type": "datasource", "query": "grafana-athena-datasource",
         "regex": ""},
        {"name": "host", "label": "Host (LIKE)", "type": "textbox", "query": "%",
         "current": {"text": "%", "value": "%"}},
    ]},
    "panels": panels,
}

OUT.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n")
print(OUT)

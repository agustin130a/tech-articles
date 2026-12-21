-- Consultas para la consola de Athena: workgroup grafana, base alb_logs.
-- Filtrar siempre por day (yyyy/MM/dd): sin ese filtro, la consulta lee todo el bucket.

-- 1. Respuestas 504 por endpoint de un día.
--    target_status_code = '-' quiere decir que el ALB cortó el pedido y la aplicación nunca respondió.
SELECT domain_name, request_verb,
       regexp_replace(url_extract_path(request_url), '/([0-9a-f-]{8,}|[0-9]+)', '/{id}') AS ruta,
       target_status_code, count(*) AS errores
FROM access
WHERE day = '2026/12/20' AND elb_status_code = 504
GROUP BY 1, 2, 3, 4
ORDER BY errores DESC;

-- 2. Rutas más lentas de un día (tiempo de la aplicación). Excluye websockets y los pedidos que cortó
--    el ALB (target_processing_time = -1). El tipo h2 también es HTTP: no filtrar solo http y https.
SELECT domain_name, request_verb, url_extract_path(request_url) AS ruta, count(*) AS pedidos,
       approx_percentile(target_processing_time, 0.95) AS p95
FROM access
WHERE day = '2026/12/20' AND type NOT IN ('ws', 'wss') AND target_processing_time >= 0
GROUP BY 1, 2, 3
HAVING count(*) >= 20
ORDER BY p95 DESC
LIMIT 20;

-- 3. Control contra CloudWatch, para un día UTC completo. Los archivos de un día pueden traer pedidos
--    de los últimos minutos del día anterior: filtrar por time y leer dos particiones.
--    pedidos - sin_target tiene que dar cerca de RequestCount, que no cuenta los pedidos rechazados antes
--    de elegir un target (respuestas fijas, redirecciones). e504 tiene que coincidir con HTTPCode_ELB_504_Count.
SELECT count(*) AS pedidos,
       count_if(target_group_arn = '-') AS sin_target,
       count_if(elb_status_code = 504) AS e504
FROM access
WHERE day BETWEEN '2026/12/20' AND '2026/12/21'
  AND from_iso8601_timestamp(time) >= TIMESTAMP '2026-12-20 00:00:00'
  AND from_iso8601_timestamp(time) < TIMESTAMP '2026-12-21 00:00:00';

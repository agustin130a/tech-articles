#!/usr/bin/env python3
"""Diagrama: cómo se consultan los errores por endpoint de un ALB con Athena y Grafana.

Regenerar desde esta carpeta con `python3 arquitectura.py`. Requiere rsvg-convert y las fuentes Liberation Sans y
DejaVu Sans Mono. Escribe arquitectura.excalidraw.png, que se abre y edita en https://excalidraw.com.
"""
from excalidraw import *  # noqa: F403

W, H = 1900, 1060
AWS_ORANGE, AWS_BG = "#ED7100", "#FFFBF6"


def cuenta(x, y, w, h, titulo):
    rect(x, y, w, h, stroke=AWS_ORANGE, bg=AWS_BG, sw=1.5, style="dashed")
    icon("aws-account", x + 12, y + 10, 28)
    text(x + 48, y + 14, titulo, size=16, color=AWS_ORANGE)


def etiqueta(x, y, s, color=NAVY):
    text(x, y, s, size=13.5, color=color)


text(40, 26, "Cómo se consultan los errores por endpoint de un ALB", size=32, color=NAVY)
text(40, 72, "Los logs de acceso quedan en S3, Athena los lee con SQL y Grafana muestra el resultado. Los números "
     "siguen el paso a paso de abajo.", size=17, color=MUTED)

rect(30, 190, 190, 100)
icon("users", 44, 204, 40)
text(96, 204, "Clientes", size=17)
text(96, 227, "web, apps\ny APIs", size=13, color=MUTED)

cuenta(250, 115, 1140, 660, "Cuenta de la aplicación")
cuenta(1420, 115, 450, 660, "Cuenta de observabilidad")

# Fila 1: tráfico y métricas
card(280, 180, 300, 120, "alb", "ALB público", "IngressClassParams", "Si la aplicación no responde\nantes del idle timeout, da 504")
card(660, 180, 300, 120, "eks", "Aplicaciones", "EKS Auto Mode", "No ven los 504 que\ncorta el ALB")
card(1010, 180, 350, 120, "cloudwatch", "CloudWatch", "métricas del ALB", "Cuántos pedidos y errores,\npor ALB y por target group")
arrow([(220, 240), (280, 240)], color=CYAN)
arrow([(580, 240), (660, 240)], color=CYAN)
arrow([(430, 180), (430, 150), (1185, 150), (1185, 180)], color=SLATE, style="dashed", sw=2)
etiqueta(780, 128, "métricas cada minuto", color=SLATE)

# Fila 2: logs y catálogo
card(280, 390, 300, 130, "s3", "Bucket de logs", "SSE-S3", "Un .gz por nodo del ALB\ncada 5 minutos")
card(660, 390, 300, 130, "glue", "Glue Data Catalog", "alb_logs.access", "Columnas, regex y una\npartición por día")
arrow([(430, 300), (430, 390)])
badge(430, 345, 1)
etiqueta(452, 336, "logs de acceso")

# Fila 3: consulta
card(280, 600, 300, 130, "s3", "Resultados", "grafana-athena-query-results-…", "Se borran a los 7 días")
card(660, 600, 300, 130, "athena", "Athena", "workgroup grafana", "Corta la consulta\nsi pasa 10 GB")
card(1010, 600, 350, 130, "iam-role", "Rol de lectura", "lo asume Grafana", "Athena, Glue y el\nbucket de logs")
arrow([(810, 600), (810, 520)])
badge(810, 560, 3)
etiqueta(832, 551, "esquema")
arrow([(660, 640), (620, 640), (620, 470), (580, 470)])
badge(620, 555, 4)
etiqueta(642, 546, "días del rango")
arrow([(660, 700), (580, 700)])
badge(620, 700, 5)
arrow([(1010, 665), (960, 665)])
arrow([(1185, 600), (1185, 300)], color=SLATE, style="dashed", sw=2)

# Observabilidad: Grafana
card(1445, 180, 400, 130, "amg", "Amazon Managed Grafana", "plugin de Athena", "Data sources CloudWatch\ny Athena")
card(1445, 390, 400, 120, "grafana", "Métricas del ALB", "CloudWatch · cada 1 min", "Cuántos errores y\nlatencia por aplicación")
card(1445, 590, 400, 140, "grafana", "ALB: endpoints", "Athena · sin refresco automático",
     "Errores por ruta, rutas\nmás lentas y por cliente")
arrow([(1645, 310), (1645, 390)], color=SLATE, style="dashed", sw=2)
arrow([(1820, 310), (1820, 590)])
arrow([(1470, 310), (1470, 350), (1400, 350), (1400, 665), (1360, 665)])
badge(1400, 500, 2)
etiqueta(1270, 360, "sts:AssumeRole")

# Paso a paso
Y = 800
rect(30, Y, 1840, 230)
text(50, Y + 16, "Qué pasa al abrir el dashboard de endpoints", size=17, color=NAVY)
pasos = [
    "El ALB escribe cada pedido en un .gz del bucket de logs, cada 5 minutos.",
    "Grafana asume el rol de la cuenta de la aplicación y lanza la consulta en Athena.",
    "Athena toma de Glue cómo separar cada línea en columnas.",
    "Lee solo las carpetas de los días del rango: se paga por lo que lee.",
    "Guarda el resultado en el bucket de resultados y Grafana lo dibuja.",
]
for i, p in enumerate(pasos):
    badge(64, Y + 68 + i * 32, i + 1)
    text(90, Y + 59 + i * 32, p, size=14.5, max_w=1740)

save("arquitectura.excalidraw.png", W, H)

"""Sniffer sin Qt: clasifica lo que ve el navegador, lo sondea y decide.

La parte con navegador (interceptor y cookies de Qt) vive en `ui/browser/` y
solo envía `CandidateIn`; aquí se decide qué es candidato, qué es un segmento
suelto, cuándo caduca y si es DRM.
"""

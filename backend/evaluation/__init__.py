"""Harness de evaluación reproducible de TriageMap (ventana OpenJ9).

Módulos:
  config       parámetros congelados (fuente única de verdad)
  environment  captura de entorno -> env-lock.json
  dataset      carga determinista de la ventana (vectores + DB alineados)
  freeze       CLI que congela entorno e imprime config + resumen de datos

Las evaluaciones concretas (recomendador, agrupamiento, etiqueta) de las
Fases 5-7 se apoyan en config + dataset.
"""

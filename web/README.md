# Demo del mapa (DengueReady)

Abre `web/demo/index.html` en el navegador. El modo 3D carga `three.js` desde internet.

**Las cifras y los hospitales son inventados.** Los límites y códigos de departamentos y
municipios son del DANE (`data/reference/geografia/`).

`geo.js` es generado. Para rehacerlo: `python web/demo/prepare_geo.py`.

## Datos de la demo

`data.js` tiene solo totales (por municipio y por institución que notificó). Se genera con:

```bash
uv run --extra ml python -m dengue_pipeline.stacking --cases <sivigila.parquet> --test-start 2022-01 --climate --out <backtest.csv>
uv run --extra ml python -m dengue_pipeline.report_data --cases <sivigila.parquet> --backtest <backtest.csv>
```

Los conteos de 1 a 4 se ocultan y los hospitales con menos de 20 casos no muestran porcentajes.
`report.js` es el asistente de reportes: arma el texto en el navegador, sin enviar datos.

# FacturaOF1 Backend

API central y fuente de verdad de la plataforma. Contiene los dominios ERP,
autenticación, multiempresa, fiscalidad, POS, Firmador y contratos de
Automation. Los productos frontend consumen este API; no comparten su base de
datos ni importan sus módulos internos.

```powershell
python manage.py check
python -m compileall -q apps config manage.py
docker compose --env-file .env.example config --quiet
```

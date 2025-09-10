#!/bin/bash
# Inicia o servidor de display virtual em segundo plano
Xvfb :99 -screen 0 1280x1024x24 > /dev/null 2>&1 &

# Inicia o servidor web Gunicorn
# Ele irá servir a aplicação definida no arquivo 'app.py'
exec gunicorn --bind 0.0.0.0:5000 --workers 1 --threads 4 --timeout 300 app:app
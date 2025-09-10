# Dockerfile
FROM python:3.11-slim

# Variável de ambiente para o display virtual
ENV DISPLAY=:99

# Instala dependências do sistema
RUN apt-get update && apt-get install -y \
    wget gnupg unzip curl jq xvfb \
    && rm -rf /var/lib/apt/lists/*

# Instala Google Chrome
RUN mkdir -p /etc/apt/keyrings \
    && wget -q -O - https://dl.google.com/linux/linux_signing_key.pub | gpg --dearmor -o /etc/apt/keyrings/google-chrome.gpg \
    && echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/google-chrome.gpg] http://dl.google.com/linux/chrome/deb/ stable main" > /etc/apt/sources.list.d/google-chrome.list \
    && apt-get update \
    && apt-get install -y google-chrome-stable \
    && rm -rf /var/lib/apt/lists/*

# Instala o ChromeDriver correspondente
RUN CHROME_DRIVER_URL=$(curl -sS https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions-with-downloads.json | jq -r '.channels.Stable.downloads.chromedriver[] | select(.platform=="linux64") | .url') \
    && curl -sS -o /tmp/chromedriver.zip $CHROME_DRIVER_URL \
    && unzip -qq /tmp/chromedriver.zip -d /usr/local/bin/ \
    && mv /usr/local/bin/chromedriver-linux64/chromedriver /usr/local/bin/chromedriver \
    && rm -rf /tmp/chromedriver.zip /usr/local/bin/chromedriver-linux64 \
    && chmod +x /usr/local/bin/chromedriver

# Prepara o ambiente da aplicação
WORKDIR /app

# <-- MUDANÇA PRINCIPAL AQUI
# Remove a cópia do requirements.txt e instala os pacotes diretamente
RUN pip install --no-cache-dir gunicorn flask pandas selenium

# Copia todos os arquivos da aplicação
COPY . .

# Garante que o script de inicialização seja executável
RUN chmod +x /app/start_server.sh

# Expõe a porta que o Gunicorn vai usar
EXPOSE 5000

# Comando para iniciar o servidor
CMD ["/app/start_server.sh"]
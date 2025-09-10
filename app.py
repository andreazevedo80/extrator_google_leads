# app.py
from flask import Flask, render_template, request, send_from_directory, flash
import os
import threading
from extractor_logic import run_extraction

app = Flask(__name__)
# Chave secreta para usar 'flash messages'
app.secret_key = 'uma-chave-secreta-muito-segura'

OUTPUT_FOLDER = 'output'
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

@app.route('/')
def index():
    """Exibe a página principal e lista os arquivos disponíveis para download."""
    files = sorted(
        [f for f in os.listdir(OUTPUT_FOLDER) if f.endswith('.csv')],
        reverse=True
    )
    return render_template('index.html', files=files)

@app.route('/extract', methods=['POST'])
def extract():
    """Recebe os dados do formulário e inicia a extração em uma nova thread."""
    query = request.form.get('query')
    segmento = request.form.get('segmento')

    if not query or not segmento:
        flash('Erro: Os campos de busca e segmento são obrigatórios.', 'error')
        return index()

    # Executa a função de extração em uma thread separada
    # Isso permite que a página responda imediatamente
    thread = threading.Thread(target=run_extraction, args=(query, segmento))
    thread.start()

    flash(f"Extração iniciada para '{query}'. O processo pode levar alguns minutos. A página será atualizada com o novo arquivo quando estiver pronto.", 'success')
    return index()

@app.route('/download/<filename>')
def download_file(filename):
    """Serve um arquivo específico da pasta de output."""
    return send_from_directory(OUTPUT_FOLDER, filename, as_attachment=True)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
# app.py - Versão 3 com busca real de CNPJ e Capital Social em 3 passos
from flask import Flask, render_template, request, send_from_directory, flash, redirect, url_for, jsonify
import os
import threading
import uuid
import json
from extractor_logic import run_extraction
from cnpj_enricher import enrich_csv_with_cnpj_data, enrich_step2_find_cnpj, enrich_step3_capital_by_cnpj

app = Flask(__name__)
app.secret_key = 'uma-chave-secreta-muito-segura'

OUTPUT_FOLDER = 'output'
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

@app.route('/')
def index():
    """Exibe a página principal e lista os arquivos disponíveis para download."""
    try:
        files = sorted(
            [f for f in os.listdir(OUTPUT_FOLDER) if f.endswith('.csv')],
            reverse=True
        )
    except FileNotFoundError:
        files = []
    return render_template('index.html', files=files)

@app.route('/extract', methods=['POST'])
def extract():
    """Recebe os dados do formulário e inicia a extração em uma nova thread."""
    query = request.form.get('query')
    segmento = request.form.get('segmento')
    max_results_str = request.form.get('max_results')
    max_results = int(max_results_str) if max_results_str and max_results_str.isdigit() else None

    if not query or not segmento:
        flash('Erro: Os campos de busca e segmento são obrigatórios.', 'error')
        return redirect(url_for('index'))

    job_id = str(uuid.uuid4())
    
    thread = threading.Thread(target=run_extraction, args=(query, segmento, max_results, job_id))
    thread.start()

    return redirect(url_for('progress', job_id=job_id))

@app.route('/refine/<filename>', methods=['POST'])
def refine_data(filename):
    """Inicia o processo de refinamento completo (CNPJ + Capital Social)."""
    if not filename.endswith('.csv'):
        flash('Erro: Arquivo deve ser um CSV.', 'error')
        return redirect(url_for('index'))
    
    file_path = os.path.join(OUTPUT_FOLDER, filename)
    if not os.path.exists(file_path):
        flash('Erro: Arquivo não encontrado.', 'error')
        return redirect(url_for('index'))

    job_id = str(uuid.uuid4())
    
    # Inicia o refinamento completo em uma thread separada
    thread = threading.Thread(target=enrich_csv_with_cnpj_data, args=(file_path, job_id))
    thread.start()

    return redirect(url_for('progress', job_id=job_id))

@app.route('/refine/cnpj-by-name/<filename>', methods=['POST'])
def refine_cnpj_by_name(filename):
    """Passo 2: Busca CNPJ pelo nome da empresa."""
    if not filename.endswith('.csv'):
        flash('Erro: Arquivo deve ser um CSV.', 'error')
        return redirect(url_for('index'))
    
    file_path = os.path.join(OUTPUT_FOLDER, filename)
    if not os.path.exists(file_path):
        flash('Erro: Arquivo não encontrado.', 'error')
        return redirect(url_for('index'))

    job_id = str(uuid.uuid4())
    
    # Inicia busca de CNPJ por nome em uma thread separada
    thread = threading.Thread(target=enrich_step2_find_cnpj, args=(file_path, job_id))
    thread.start()

    return redirect(url_for('progress', job_id=job_id))

@app.route('/refine/capital-by-cnpj/<filename>', methods=['POST'])
def refine_capital_by_cnpj(filename):
    """Passo 3: Busca Capital Social pelo CNPJ."""
    if not filename.endswith('.csv'):
        flash('Erro: Arquivo deve ser um CSV.', 'error')
        return redirect(url_for('index'))
    
    file_path = os.path.join(OUTPUT_FOLDER, filename)
    if not os.path.exists(file_path):
        flash('Erro: Arquivo não encontrado.', 'error')
        return redirect(url_for('index'))

    job_id = str(uuid.uuid4())
    
    # Inicia busca de Capital Social por CNPJ em uma thread separada
    thread = threading.Thread(target=enrich_step3_capital_by_cnpj, args=(file_path, job_id))
    thread.start()

    return redirect(url_for('progress', job_id=job_id))

@app.route('/progress/<job_id>')
def progress(job_id):
    return render_template('progress.html', job_id=job_id)

@app.route('/status/<job_id>')
def status(job_id):
    log_file_path = os.path.join(OUTPUT_FOLDER, f'log_{job_id}.txt')
    status_file_path = os.path.join(OUTPUT_FOLDER, f'status_{job_id}.json')
    
    if os.path.exists(status_file_path):
        return jsonify({'status': 'complete', 'log_content': read_log_file(log_file_path)})

    return jsonify({'status': 'running', 'log_content': read_log_file(log_file_path)})

def read_log_file(path):
    if not os.path.exists(path):
        return ""
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()

@app.route('/download/<filename>')
def download_file(filename):
    return send_from_directory(OUTPUT_FOLDER, filename, as_attachment=True)

@app.route('/delete/<filename>', methods=['POST'])
def delete_file(filename):
    """Exclui um arquivo da pasta de output de forma segura."""
    
    file_path = os.path.join(OUTPUT_FOLDER, filename)
    abs_file_path = os.path.abspath(file_path)
    abs_output_path = os.path.abspath(OUTPUT_FOLDER)
    
    if not abs_file_path.startswith(abs_output_path):
        flash('Tentativa de exclusão inválida.', 'error')
        return redirect(url_for('index'))

    try:
        if os.path.exists(abs_file_path):
            os.remove(abs_file_path)
            flash(f'Arquivo "{filename}" excluído com sucesso!', 'success')
        else:
            flash(f'Arquivo "{filename}" não encontrado.', 'error')
    except Exception as e:
        flash(f'Erro ao excluir o arquivo: {e}', 'error')

    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
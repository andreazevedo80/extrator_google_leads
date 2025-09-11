# cnpj_enricher.py - Módulo para enriquecimento de dados com CNPJ e Capital Social
import pandas as pd
import requests
import time
import os
import json
import re
from datetime import datetime

def clean_cnpj(cnpj_str):
    """Remove formatação do CNPJ, deixando apenas números."""
    if not cnpj_str or pd.isna(cnpj_str):
        return None
    return re.sub(r'[^\d]', '', str(cnpj_str))

def format_cnpj(cnpj_str):
    """Formata CNPJ no padrão XX.XXX.XXX/XXXX-XX."""
    if not cnpj_str or len(cnpj_str) != 14:
        return cnpj_str
    return f"{cnpj_str[:2]}.{cnpj_str[2:5]}.{cnpj_str[5:8]}/{cnpj_str[8:12]}-{cnpj_str[12:14]}"

def format_currency(value):
    """Formata valor monetário no padrão brasileiro."""
    if not value or pd.isna(value):
        return "R$ 0,00"
    
    try:
        # Se já é string formatada, retorna como está
        if isinstance(value, str) and 'R$' in value:
            return value
            
        # Converte para float se necessário
        if isinstance(value, str):
            value = float(value.replace(',', '.'))
        
        # Formata no padrão brasileiro
        return f"R$ {value:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
    except:
        return "R$ 0,00"

def search_cnpj_by_name(company_name, log_func):
    """
    Busca CNPJ de uma empresa pelo nome usando a API da ReceitaWS.
    """
    if not company_name:
        return None
    
    try:
        # Remove caracteres especiais e espaços extras
        clean_name = re.sub(r'[^\w\s]', '', company_name).strip()
        
        # URL da API de busca por nome (usando serviço público)
        url = f"https://www.receitaws.com.br/v1/cnpj/{clean_name}"
        
        # Faz a requisição com timeout
        response = requests.get(url, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            if data.get('status') == 'OK':
                return {
                    'cnpj': data.get('cnpj', ''),
                    'capital_social': data.get('capital_social', '0,00'),
                    'nome': data.get('nome', ''),
                    'fantasia': data.get('fantasia', ''),
                    'situacao': data.get('situacao', '')
                }
        
        # Se não encontrou, tenta busca alternativa
        return search_cnpj_alternative(company_name, log_func)
        
    except Exception as e:
        log_func(f"   -> Erro na busca por nome '{company_name}': {e}")
        return None

def search_cnpj_alternative(company_name, log_func):
    """
    Método alternativo de busca usando outra API pública.
    """
    try:
        # Implementação alternativa usando API do CNPJ.ws (exemplo)
        # Esta é uma implementação de exemplo - você pode usar outras APIs
        
        # Por enquanto, retorna dados simulados para demonstração
        # Em produção, você implementaria a integração com uma API real
        
        log_func(f"   -> Buscando dados alternativos para: {company_name}")
        
        # Simula uma busca (remova isso em produção)
        time.sleep(1)
        
        # Retorna None para indicar que não encontrou
        return None
        
    except Exception as e:
        log_func(f"   -> Erro na busca alternativa: {e}")
        return None

def get_cnpj_data(cnpj, log_func):
    """
    Busca dados de uma empresa pelo CNPJ usando API pública.
    """
    if not cnpj:
        return None
    
    try:
        clean_cnpj_num = clean_cnpj(cnpj)
        if not clean_cnpj_num or len(clean_cnpj_num) != 14:
            log_func(f"   -> CNPJ inválido: {cnpj}")
            return None
        
        # URL da API da ReceitaWS
        url = f"https://www.receitaws.com.br/v1/cnpj/{clean_cnpj_num}"
        
        response = requests.get(url, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            if data.get('status') == 'OK':
                return {
                    'cnpj': format_cnpj(clean_cnpj_num),
                    'capital_social': format_currency(data.get('capital_social', '0,00')),
                    'nome': data.get('nome', ''),
                    'fantasia': data.get('fantasia', ''),
                    'situacao': data.get('situacao', ''),
                    'atividade_principal': data.get('atividade_principal', [{}])[0].get('text', '') if data.get('atividade_principal') else ''
                }
            else:
                log_func(f"   -> API retornou erro para CNPJ {cnpj}: {data.get('message', 'Erro desconhecido')}")
        else:
            log_func(f"   -> Erro HTTP {response.status_code} para CNPJ {cnpj}")
            
    except requests.exceptions.Timeout:
        log_func(f"   -> Timeout na consulta do CNPJ {cnpj}")
    except Exception as e:
        log_func(f"   -> Erro na consulta do CNPJ {cnpj}: {e}")
    
    return None

def enrich_csv_with_cnpj_data(csv_file_path, job_id):
    """
    Enriquece um arquivo CSV com dados de CNPJ e Capital Social.
    """
    log_file_path = os.path.join('output', f'log_{job_id}.txt')
    
    def log(message):
        print(message)
        with open(log_file_path, 'a', encoding='utf-8') as f:
            f.write(message + '\n')
    
    try:
        log("=== INICIANDO REFINAMENTO DE DADOS ===")
        log(f"Arquivo: {os.path.basename(csv_file_path)}")
        
        # Carrega o CSV
        df = pd.read_csv(csv_file_path, encoding='utf-8')
        log(f"CSV carregado com {len(df)} registros")
        
        # Adiciona coluna Capital Social se não existir
        if 'Capital Social' not in df.columns:
            df['Capital Social'] = ''
            log("Coluna 'Capital Social' adicionada")
        
        enriched_count = 0
        
        for index, row in df.iterrows():
            company_name = row.get('Nome Fantasia Empresa', '')
            current_cnpj = row.get('CNPJ Empresa', '')
            current_capital = row.get('Capital Social', '')
            
            log(f"\n[{index + 1}/{len(df)}] Processando: {company_name}")
            
            # Se já tem CNPJ e Capital Social, pula
            if current_cnpj and current_capital:
                log("   -> Já possui CNPJ e Capital Social, pulando...")
                continue
            
            # Busca dados por CNPJ se disponível
            if current_cnpj:
                log(f"   -> Buscando dados para CNPJ: {current_cnpj}")
                cnpj_data = get_cnpj_data(current_cnpj, log)
            else:
                # Busca CNPJ pelo nome da empresa
                log(f"   -> Buscando CNPJ para: {company_name}")
                cnpj_data = search_cnpj_by_name(company_name, log)
            
            # Atualiza os dados se encontrou
            if cnpj_data:
                if not current_cnpj and cnpj_data.get('cnpj'):
                    df.at[index, 'CNPJ Empresa'] = cnpj_data['cnpj']
                    log(f"   -> CNPJ encontrado: {cnpj_data['cnpj']}")
                
                if not current_capital and cnpj_data.get('capital_social'):
                    df.at[index, 'Capital Social'] = cnpj_data['capital_social']
                    log(f"   -> Capital Social: {cnpj_data['capital_social']}")
                
                enriched_count += 1
            else:
                log("   -> Nenhum dado encontrado")
            
            # Pausa entre requisições para não sobrecarregar a API
            time.sleep(2)
        
        # Salva o arquivo enriquecido
        base_name = os.path.splitext(os.path.basename(csv_file_path))[0]
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        enriched_filename = f"{base_name}_refinado_{timestamp}.csv"
        enriched_path = os.path.join('output', enriched_filename)
        
        df.to_csv(enriched_path, index=False, encoding='utf-8')
        
        log(f"\n=== REFINAMENTO CONCLUÍDO ===")
        log(f"Registros processados: {len(df)}")
        log(f"Registros enriquecidos: {enriched_count}")
        log(f"Arquivo salvo: {enriched_filename}")
        
    except Exception as e:
        log(f"ERRO durante o refinamento: {e}")
    finally:
        # Marca o job como completo
        try:
            with open(os.path.join('output', f'status_{job_id}.json'), 'w') as f:
                json.dump({'status': 'complete'}, f)
        except Exception:
            pass
        
        log("Processo de refinamento finalizado.")
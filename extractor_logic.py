# extractor_logic.py - Versão 2 com Capital Social
import time
import os
import re
import pandas as pd
import json
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

def setup_driver():
    options = webdriver.ChromeOptions()
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36")
    service = Service()
    return webdriver.Chrome(service=service, options=options)

def parse_address(address_string):
    """
    Função especialista em quebrar um endereço brasileiro em partes.
    Ex: "R. Terra Grande, 166 - Iputinga, Recife - PE, 50800-370"
    """
    if not address_string:
        return {}

    parsed = {}
    
    # 1. Extrai CEP (ex: 50800-370)
    cep_match = re.search(r'(\d{5}-\d{3})', address_string)
    if cep_match:
        parsed['CEP'] = cep_match.group(1)
        address_string = address_string.replace(parsed['CEP'], '').strip()

    # 2. Extrai Estado (ex: PE)
    state_match = re.search(r'([A-Z]{2}),?\s*$', address_string.strip(' ,-'))
    if state_match:
        parsed['Estado'] = state_match.group(1)
        # Remove o estado e o separador (hífen ou vírgula) que o precede
        address_string = re.sub(r'[\s,-]+' + parsed['Estado'] + r',?\s*$', '', address_string).strip(' ,-')

    # 3. O que sobrou, divide entre cidade e o resto
    parts = [p.strip() for p in address_string.split(',') if p.strip()]
    if len(parts) > 1:
        # Pega a última parte como cidade/bairro
        cidade_bairro_part = parts[-1]
        cidade_bairro_split = [p.strip() for p in cidade_bairro_part.split('-') if p.strip()]
        
        if len(cidade_bairro_split) >= 2:
            parsed['Cidade'] = cidade_bairro_split[-1]
            parsed['Bairro'] = cidade_bairro_split[-2] if len(cidade_bairro_split) > 1 else None
        else:
            parsed['Cidade'] = cidade_bairro_part.strip()
            parsed['Bairro'] = None
        
        # Remove a última parte (cidade/bairro) das parts
        logradouro_parts = parts[:-1]
        address_string = ', '.join(logradouro_parts)
        
    # 4. Separa número do logradouro
    if address_string:
        # Procura por número no final (pode ter letra junto, como "166 - Sala 13")
        number_match = re.search(r',?\s*(\d+(?:\s*-\s*[\w\s]+)?)\s*$', address_string)
        if number_match:
            parsed['Número'] = number_match.group(1).strip()
            parsed['Logradouro'] = address_string[:number_match.start()].strip(' ,-')
        else:
            parsed['Logradouro'] = address_string
            parsed['Número'] = None
    
    return parsed

def save_to_csv(data, query):
    if not data: 
        return "Nenhum dado para salvar."
    
    # ATUALIZADO: Nova ordem das colunas incluindo Capital Social
    header_template = [
        'Nome Fantasia Empresa', 'CNPJ Empresa', 'Capital Social', 'Segmento',
        'Telefone Contato', 'Email Contato', 'Nome Contato', 'CEP', 'Logradouro',
        'Número', 'Bairro', 'Cidade', 'Estado', 'Título Oportunidade', 'Valor Oportunidade'
    ]
    
    df = pd.DataFrame(data)
    
    # Garante que todas as colunas do template existam, preenchendo com vazio se não
    for col in header_template:
        if col not in df.columns:
            df[col] = ''
    
    # Reordena o DataFrame para bater com a ordem do template
    df = df[header_template]
    
    output_dir = 'output'
    os.makedirs(output_dir, exist_ok=True)
    safe_query_name = "".join(x for x in query if x.isalnum() or x in " _-").rstrip()
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    filename = f"{timestamp}_{safe_query_name}.csv"
    output_path = os.path.join(output_dir, filename)
    df.to_csv(output_path, index=False, sep=',', encoding='utf-8')
    return f"Dados salvos com sucesso em: {output_path}"

def run_extraction(query, segmento, max_results, job_id):
    log_file_path = os.path.join('output', f'log_{job_id}.txt')
    
    def log(message):
        print(message)
        with open(log_file_path, 'a', encoding='utf-8') as f:
            f.write(message + '\n')
    
    log(f"Iniciando extração para: '{query}' com segmento '{segmento}'")
    driver = None
    results = []
    
    try:
        driver = setup_driver()
        log("Navegador configurado.")
        
        # URL CORRETA do Google Maps
        url = f"https://www.google.com/maps/search/{query.replace(' ', '+')}"
        driver.get(url)
        log(f"Acessando URL: {url}")
        time.sleep(5)

        # Tenta lidar com formulário de consentimento se aparecer
        try:
            consent_form = WebDriverWait(driver, 5).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "form[action*='consent']"))
            )
            reject_button = consent_form.find_element(
                By.XPATH, ".//button[.//span[contains(text(), 'Rejeitar tudo')]]"
            )
            reject_button.click()
            log("Formulário de consentimento encontrado e rejeitado.")
            time.sleep(2)
        except Exception:
            log("Nenhum formulário de consentimento encontrado, continuando...")
        
        # Aguarda a lista de resultados carregar
        try:
            WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'div[role="feed"]'))
            )
            log("Página de resultados carregada.")
        except TimeoutException:
            log("ERRO: Página de resultados não carregou. Verifique a consulta.")
            return

        # NOVA ESTRATÉGIA: Clica diretamente nos itens da lista lateral
        scroll_attempts = 0
        processed_names = set()  # Para evitar duplicatas
        
        while len(results) < (max_results or 50):
            try:
                # Encontra todos os links clicáveis na lista lateral
                item_links = driver.find_elements(By.CSS_SELECTOR, 'a.hfpxzc')
                
                if not item_links:
                    log("Nenhum item encontrado na lista.")
                    break
                
                current_batch_found = False
                
                for link in item_links:
                    if len(results) >= (max_results or 50):
                        break
                    
                    try:
                        # Pega o nome do estabelecimento do aria-label
                        aria_label = link.get_attribute('aria-label')
                        if not aria_label or aria_label in processed_names:
                            continue
                        
                        processed_names.add(aria_label)
                        current_batch_found = True
                        
                        log(f"Clicando em: {aria_label}")
                        
                        # Clica no item
                        driver.execute_script("arguments[0].click();", link)
                        time.sleep(3)  # Aguarda carregar os detalhes
                        
                        # Extrai os dados do painel direito
                        data = extract_business_data(driver, segmento, log)
                        
                        if data and data.get('Nome Fantasia Empresa'):
                            results.append(data)
                            log(f"   -> Extraído com sucesso: {data['Nome Fantasia Empresa']}")
                        else:
                            log(f"   -> ERRO: Não foi possível extrair dados para {aria_label}")
                        
                    except Exception as e:
                        log(f"   -> ERRO ao processar item: {e}")
                        continue
                
                # Se não encontrou novos itens, tenta fazer scroll para carregar mais
                if not current_batch_found:
                    scroll_attempts += 1
                    if scroll_attempts > 3:
                        log("Não há mais resultados para carregar.")
                        break
                    
                    # Faz scroll na lista lateral
                    scrollable_div = driver.find_element(By.CSS_SELECTOR, 'div[role="feed"]')
                    driver.execute_script('arguments[0].scrollTop = arguments[0].scrollHeight', scrollable_div)
                    time.sleep(3)
                else:
                    scroll_attempts = 0
                
            except Exception as e:
                log(f"ERRO durante o processo de extração: {e}")
                break

        save_message = save_to_csv(results, query)
        log(f"\nExtração finalizada! {len(results)} empresas extraídas.")
        log(save_message)
        
    except Exception as e:
        log(f"Erro fatal durante a extração: {e}")
    finally:
        if driver:
            driver.quit()
        log("Processo de extração finalizado.")
        # Marca o job como completo
        try:
            with open(os.path.join('output', f'status_{job_id}.json'), 'w') as f:
                json.dump({'status': 'complete'}, f)
        except Exception:
            pass

def extract_business_data(driver, segmento, log):
    """
    Extrai dados de uma empresa específica do painel direito do Google Maps
    ATUALIZADO: Inclui inicialização da coluna Capital Social
    """
    data = {
        'Segmento': segmento,
        'Capital Social': ''  # NOVO: Inicializa vazio, será preenchido no refinamento
    }
    wait = WebDriverWait(driver, 10)
    
    try:
        # 1. Nome da empresa
        try:
            nome_element = wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "h1.DUwDvf.lfPIob"))
            )
            data['Nome Fantasia Empresa'] = nome_element.text.strip()
        except:
            log("   -> ERRO: Nome da empresa não encontrado")
            return None
        
        # 2. Endereço
        try:
            address_button = driver.find_element(By.CSS_SELECTOR, "button[data-item-id='address']")
            aria_label = address_button.get_attribute('aria-label')
            if aria_label:
                address_string = aria_label.replace("Endereço:", "").strip()
                # Usa nossa função para parsear o endereço
                parsed_address = parse_address(address_string)
                data.update(parsed_address)
        except NoSuchElementException:
            log("   -> Endereço não encontrado")
        except Exception as e:
            log(f"   -> ERRO ao extrair endereço: {e}")
        
        # 3. Telefone
        try:
            phone_button = driver.find_element(By.CSS_SELECTOR, "button[data-item-id^='phone:tel:']")
            aria_label = phone_button.get_attribute('aria-label')
            if aria_label:
                data['Telefone Contato'] = aria_label.replace("Telefone:", "").strip()
        except NoSuchElementException:
            log("   -> Telefone não encontrado")
        except Exception as e:
            log(f"   -> ERRO ao extrair telefone: {e}")
        
        return data
        
    except Exception as e:
        log(f"   -> ERRO geral na extração de dados: {e}")
        return None
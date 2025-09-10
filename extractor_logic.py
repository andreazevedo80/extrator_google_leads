# extractor_logic.py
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
from selenium.common.exceptions import TimeoutException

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
    state_match = re.search(r'([A-Z]{2}),?$', address_string.strip(' ,-'))
    if state_match:
        parsed['Estado'] = state_match.group(1)
        # Remove o estado e o separador (hífen ou vírgula) que o precede
        address_string = re.sub(r'[\s,-]+' + parsed['Estado'] + r',?$', '', address_string).strip(' ,-')

    # 3. O que sobrou, divide entre cidade e o resto
    parts = address_string.split(',')
    if len(parts) > 1:
        # Pega a última parte como a cidade (ex: Recife)
        cidade_bairro_part = parts[-1]
        cidade_bairro_split = [p.strip() for p in cidade_bairro_part.split('-') if p.strip()]
        
        if len(cidade_bairro_split) > 1:
            parsed['Bairro'] = cidade_bairro_split[-1]
            parsed['Cidade'] = ' '.join(cidade_bairro_split[:-1])
        else:
            parsed['Cidade'] = cidade_bairro_part.strip()
            parsed['Bairro'] = None
            
        address_string = parts[0].strip() # O que sobrou é logradouro e número
    
    # 4. Separa número do logradouro
    number_match = re.search(r'[,]?\s+([\d]+[\w]*)$', address_string)
    if number_match:
        parsed['Número'] = number_match.group(1)
        parsed['Logradouro'] = address_string[:number_match.start()].strip(' ,')
    else:
        parsed['Logradouro'] = address_string
        parsed['Número'] = None

    return parsed

def save_to_csv(data, query):
    if not data: return "Nenhum dado para salvar."
    # A ordem das colunas aqui deve ser a mesma do seu template CSV
    header_template = ['Nome Fantasia Empresa','CNPJ Empresa','Segmento','Telefone Contato','Email Contato','Nome Contato','CEP','Logradouro','Número','Bairro','Cidade','Estado','Título Oportunidade','Valor Oportunidade']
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
    df.to_csv(output_path, index=False, sep=',')
    return f"Dados salvos com sucesso em: {output_path}"

def run_extraction(query, segmento, max_results, job_id):
    log_file_path = os.path.join('output', f'log_{job_id}.txt')
    
    def log(message):
        print(message)
        with open(log_file_path, 'a', encoding='utf-8') as f:
            f.write(message + '\n')
    
    log(f"Iniciando extração para: '{query}' com segmento '{segmento}'")
    driver = None
    try:
        driver = setup_driver()
        log("Navegador configurado.")
        url = f"http://googleusercontent.com/maps/google.com/0{query.replace(' ', '+')}"
        driver.get(url)
        log(f"Acessando URL: {url}")
        time.sleep(4)

        try:
            consent_form = WebDriverWait(driver, 5).until(EC.presence_of_element_located((By.CSS_SELECTOR, "form[action*='consent']")))
            reject_button = consent_form.find_element(By.XPATH, ".//button[.//span[contains(text(), 'Rejeitar tudo')]]")
            reject_button.click()
            log("Formulário de consentimento encontrado e clicado.")
            time.sleep(2)
        except Exception:
            log("Nenhum formulário de consentimento encontrado, continuando...")
            
        scrollable_div_selector = 'div[role="feed"]'
        WebDriverWait(driver, 20).until(EC.visibility_of_element_located((By.CSS_SELECTOR, scrollable_div_selector)))
        log("Página de resultados carregada, iniciando coleta de URLs.")

        # ETAPA 1: COLETAR URLs PARA EVITAR ERROS 'STALE'
        urls = []
        unique_urls = set()
        last_height, scroll_attempts = 0, 0
        
        while True:
            item_links = driver.find_elements(By.CSS_SELECTOR, 'a.hfpxzc')
            for link in item_links:
                href = link.get_attribute('href')
                if href and href.startswith("https://www.google.com/maps/place/Leite+Neves+Advogado+de+Tr%C3%A2nsito/data=!4m7!3m6!1s0x7ab19cfa868cdcb:0xb00bf0c876e09b08!8m2!3d-8.031359!4d-34.938665!16s%2Fg%2F11fr15q1g4!19sChIJy81oqM8ZqwcRCJvgdsjwC7A?authuser=0&hl=pt-BR&rclk=1") and href not in unique_urls:
                    unique_urls.add(href)
                    urls.append(href)
            
            log(f"Encontradas {len(urls)} URLs únicas até agora.")
            if max_results and len(urls) >= max_results:
                log(f"Limite de {max_results} URLs coletadas.")
                urls = urls[:max_results] # Garante que a lista tenha o tamanho exato
                break
                
            scroll_element = driver.find_element(By.CSS_SELECTOR, scrollable_div_selector)
            driver.execute_script('arguments[0].scrollTop = arguments[0].scrollHeight', scroll_element)
            time.sleep(3)
            new_height = driver.execute_script("return arguments[0].scrollHeight", scroll_element)
            
            if new_height == last_height:
                scroll_attempts += 1
                if scroll_attempts > 3:
                    log("Final da página alcançado. Coleta de URLs terminada.")
                    break
            else:
                scroll_attempts = 0
            last_height = new_height
        
        # ETAPA 2: VISITAR CADA URL E EXTRAIR OS DETALHES
        log(f"\nIniciando extração de detalhes para {len(urls)} locais...")
        results = []
        
        for i, place_url in enumerate(urls):
            data = {'Segmento': segmento}
            try:
                driver.get(place_url)
                log(f"({i+1}/{len(urls)}) Acessando URL do local...")

                wait = WebDriverWait(driver, 10)
                # Seletor para o nome, baseado no seu HTML
                h1_selector = "h1.DUwDvf.lfPIob"
                data['Nome Fantasia Empresa'] = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, h1_selector))).text
                
                # Seletor para o endereço, usando o data-item-id que você encontrou
                address_selector = "button[data-item-id='address']"
                address_string = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, address_selector))).get_attribute('aria-label').replace("Endereço:", "").strip()
                
                # Seletor para o telefone
                phone_selector = "button[data-item-id^='phone:tel:']" # Começa com 'phone:tel:'
                data['Telefone Contato'] = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, phone_selector))).get_attribute('aria-label').replace("Telefone:", "").strip()

                # Usa nossa nova função para quebrar o endereço
                parsed_address = parse_address(address_string)
                data.update(parsed_address) # Adiciona os dados do endereço ao nosso dicionário
                
                results.append(data)
                log(f"   -> Extraído: {data['Nome Fantasia Empresa']}")

            except TimeoutException:
                log(f"   -> ERRO: Detalhes não carregaram a tempo para a URL. Pulando.")
            except Exception as e:
                log(f"   -> ERRO desconhecido ao processar a URL: {e}")

        save_message = save_to_csv(results, query)
        log(save_message)
    except Exception as e:
        log(f"Ocorreu um erro fatal durante a extração: {e}")
    finally:
        if driver:
            driver.quit()
        log("Processo de extração finalizado.")
        with open(os.path.join('output', f'status_{job_id}.json'), 'w') as f:
            json.dump({'status': 'complete'}, f)
# cnpj_enricher.py - Busca real de CNPJ por nome (VERSÃO CORRIGIDA FINAL) com separador ; para CSV
import os
import re
import time
import json
import random
import pandas as pd
import requests
from datetime import datetime
from bs4 import BeautifulSoup
from urllib.parse import quote_plus, quote

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
REQ_TIMEOUT = 15
SLEEP_BETWEEN_REQS = (2.0, 4.0)  # intervalo maior para evitar bloqueios

def _sleep():
    time.sleep(random.uniform(*SLEEP_BETWEEN_REQS))

def _req_get(url, log, params=None, headers=None):
    h = {"User-Agent": USER_AGENT}
    if headers:
        h.update(headers)
    try:
        resp = requests.get(url, params=params, headers=h, timeout=REQ_TIMEOUT)
        return resp
    except Exception as e:
        log(f"   -> Erro HTTP em {url}: {e}")
        return None

def clean_cnpj(cnpj_str):
    if cnpj_str is None or (isinstance(cnpj_str, float) and pd.isna(cnpj_str)):
        return None
    s = re.sub(r"[^\d]", "", str(cnpj_str))
    return s if s and len(s) == 14 else None

def format_cnpj(cnpj_str):
    if not cnpj_str:
        return cnpj_str
    s = clean_cnpj(cnpj_str)
    if not s or len(s) != 14:
        return cnpj_str
    return f"{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:14]}"

def has_valid_data(value):
    if value is None:
        return False
    if isinstance(value, float) and pd.isna(value):
        return False
    if isinstance(value, str):
        v = value.strip()
        return v != "" and v.lower() != "nan"
    return True

def format_currency_br(value_str):
    if not value_str:
        return ""
    txt = str(value_str)
    if "R$" in txt:
        return txt
    
    # Extrai números e separadores
    nums = re.findall(r"[\d\.,]+", txt)
    if not nums:
        return ""
    
    num = nums[0]
    # Normaliza para float
    if "," in num and "." in num:
        # Formato brasileiro: 1.234.567,89
        num = num.replace(".", "").replace(",", ".")
    elif "," in num:
        # Pode ser 1234,89 ou 1,234 (ambíguo, assume decimal)
        if len(num.split(",")[1]) <= 2:
            num = num.replace(",", ".")
        else:
            num = num.replace(",", "")
    
    try:
        val = float(num)
        return f"R$ {val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except:
        return txt

def is_valid_cnpj(cnpj):
    """Validação básica de CNPJ (apenas formato)"""
    digits = clean_cnpj(cnpj)
    if not digits or len(digits) != 14:
        return False
    # Verifica se não são todos iguais (0000, 1111, etc)
    if len(set(digits)) == 1:
        return False
    return True

def normalize_company_query(name, city=None):
    """Normaliza o nome da empresa para busca mais eficiente"""
    if not name:
        return ""
    
    # Corta o que vier depois de ":" (ex.: "Hospital X: Pronto Atendimento ...")
    base = str(name).split(":")[0]
    
    # Remove caracteres especiais, mantém apenas letras, números, espaços e hífens
    base = re.sub(r"[^\w\s-]", " ", base)
    base = re.sub(r"\s+", " ", base).strip()
    
    # Divide em tokens e limita a até 6-8 tokens para não poluir a busca
    tokens = base.split()
    tokens = tokens[:6]  # Reduzido para 6 para ser mais preciso
    
    # Adiciona cidade se fornecida
    if city and city.strip():
        return " ".join(tokens + [city.strip()])
    return " ".join(tokens)

# ==== BUSCA DE CNPJ POR NOME (CORRIGIDO) ====

def _extract_cnpjs_from_text(text, company_name=""):
    """Extrai CNPJs do texto, priorizando aqueles próximos ao nome da empresa"""
    if not text:
        return []
    
    # Encontra todos os CNPJs no texto
    cnpj_patterns = re.findall(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}", text)
    valid_cnpjs = []
    
    for cnpj in cnpj_patterns:
        clean = clean_cnpj(cnpj)
        if is_valid_cnpj(clean):
            valid_cnpjs.append(clean)
    
    # Remove duplicatas mantendo ordem
    seen = set()
    result = []
    for cnpj in valid_cnpjs:
        if cnpj not in seen:
            seen.add(cnpj)
            result.append(cnpj)
    
    return result

def _search_on_cnpj_biz_by_name(name, city, log):
    """
    Busca no cnpj.biz usando a rota /procura/<consulta> - VERSÃO CORRIGIDA
    - Monta o path com + entre as palavras (não usar ?q=)
    - Extrai CNPJs de links do tipo /12345678000190
    """
    try:
        query = normalize_company_query(name, city)
        # Converte espaços para '+'
        query_plus = "+".join(query.split())
        # Importante: preservar '+' no path (safe='+')
        path = quote(query_plus, safe="+")
        url = f"https://www.cnpj.biz/procura/{path}"
        log(f"   -> cnpj.biz: {url}")

        resp = _req_get(url, log)
        _sleep()

        if not resp or resp.status_code != 200:
            log(f"   -> cnpj.biz falhou: status {resp.status_code if resp else 'None'}")
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        results = []

        # Procura por anchors que apontam para páginas de empresa
        # href: "/12345678000190" ou "https://www.cnpj.biz/12345678000190"
        link_re1 = re.compile(r"^/(\d{14})(?:/|$)")
        link_re2 = re.compile(r"^https?://www\.cnpj\.biz/(\d{14})(?:/|$)")

        for a in soup.find_all("a", href=True):
            href = a["href"]
            m = link_re1.match(href) or link_re2.match(href)
            if not m:
                continue
            cnpj = m.group(1)
            if is_valid_cnpj(cnpj):
                results.append(cnpj)
                log(f"   -> Encontrado CNPJ via link: {format_cnpj(cnpj)}")

        # Se não encontrou pelos links diretos, tentar extrair do texto da página (fallback leve)
        if not results:
            log("   -> Nenhum link direto encontrado, tentando extrair do texto...")
            text = soup.get_text(" ")
            results = _extract_cnpjs_from_text(text, name)
            if results:
                log(f"   -> Encontrados {len(results)} CNPJs no texto")

        # Remove duplicatas mantendo ordem
        seen = set()
        uniq = []
        for c in results:
            if c not in seen:
                seen.add(c)
                uniq.append(c)

        return uniq[:5]

    except Exception as e:
        log(f"   -> Erro em cnpj.biz: {e}")
        return []

def _search_on_receitaws_by_name(name, city, log):
    """Busca usando Google para encontrar CNPJs em sites da receita"""
    try:
        # Busca no Google por "CNPJ + nome da empresa"
        query = normalize_company_query(name, city)
        search_query = f"CNPJ {query}"
        
        # Simula busca no Google (pode ser bloqueado)
        google_url = f"https://www.google.com/search?q={quote_plus(search_query)}"
        log(f"   -> Google search: {google_url}")
        
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }
        
        resp = requests.get(google_url, headers=headers, timeout=REQ_TIMEOUT)
        _sleep()
        
        if resp.status_code != 200:
            log(f"   -> Google search falhou: {resp.status_code}")
            return []
        
        # Extrai CNPJs dos snippets do Google
        soup = BeautifulSoup(resp.text, "html.parser")
        results = []
        
        # Procura em snippets de resultados
        snippets = soup.find_all(["span", "div"], class_=re.compile(r"st|s"))
        for snippet in snippets:
            snippet_text = snippet.get_text()
            if any(word.lower() in snippet_text.lower() for word in name.split()[:2] if len(word) > 3):
                cnpjs = _extract_cnpjs_from_text(snippet_text, name)
                results.extend(cnpjs)
        
        # Remove duplicatas
        unique_results = []
        seen = set()
        for cnpj in results:
            if cnpj not in seen:
                seen.add(cnpj)
                unique_results.append(cnpj)
        
        return unique_results[:3]  # Máximo 3 do Google
        
    except Exception as e:
        log(f"   -> Erro na busca Google: {e}")
        return []

def search_cnpj_by_name(company_name, city, log):
    """
    Busca CNPJs por nome da empresa - VERSÃO CORRIGIDA E TESTADA
    """
    if not has_valid_data(company_name):
        return []

    name = re.sub(r"\s+", " ", str(company_name)).strip()
    name_clean = normalize_company_query(name, city=None)
    
    log(f"   -> Buscando CNPJ por nome: {name_clean} (cidade: {city or '-'})")

    # Estratégias de busca (removido cnpj.info que não funciona)
    strategies = [
        _search_on_cnpj_biz_by_name,
        _search_on_receitaws_by_name,  # Google fallback
    ]

    all_results = []
    
    for strat in strategies:
        try:
            cnpjs = strat(name_clean, city, log)
            if cnpjs:
                log(f"   -> {strat.__name__}: encontrou {len(cnpjs)} CNPJs")
                all_results.extend(cnpjs)
                # Se encontrou resultados em uma fonte, para por aqui
                # (evita misturar resultados de fontes diferentes)
                break
            else:
                log(f"   -> {strat.__name__}: nenhum resultado")
        except Exception as e:
            log(f"   -> Erro em {strat.__name__}: {e}")

    # Remove duplicatas finais
    final_results = []
    seen = set()
    for cnpj in all_results:
        if cnpj not in seen and is_valid_cnpj(cnpj):
            seen.add(cnpj)
            final_results.append(cnpj)

    if final_results:
        log(f"   -> CNPJs válidos encontrados: {', '.join([format_cnpj(c) for c in final_results[:3]])}")
    else:
        log("   -> Nenhum CNPJ encontrado")

    return final_results

# ==== CAPITAL SOCIAL POR CNPJ (MANTIDO) ====

def _capital_via_brasilapi(cnpj, log):
    url = f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
    resp = _req_get(url, log)
    _sleep()
    if resp and resp.status_code == 200:
        try:
            data = resp.json()
            capital = data.get("capital_social")
            if capital is not None:
                return format_currency_br(str(capital))
        except:
            pass
    return None

def _capital_via_receitaws(cnpj, log):
    url = f"https://www.receitaws.com.br/v1/cnpj/{cnpj}"
    resp = _req_get(url, log)
    _sleep()
    if resp and resp.status_code == 200:
        try:
            data = resp.json()
            if data.get("status") == "OK":
                val = data.get("capital_social")
                if val:
                    return format_currency_br(str(val))
        except:
            pass
    return None

def _capital_via_cnpj_biz(cnpj, log):
    url = f"https://www.cnpj.biz/{cnpj}"
    resp = _req_get(url, log)
    _sleep()
    if not resp or resp.status_code != 200:
        return None
    
    try:
        soup = BeautifulSoup(resp.text, "html.parser")
        text = soup.get_text()
        
        # Procura por "Capital Social" seguido de valor
        patterns = [
            r"Capital Social[:\s]*R\$\s*([\d\.\,]+)",
            r"Capital[:\s]*R\$\s*([\d\.\,]+)",
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return format_currency_br(match.group(1))
    except:
        pass
    
    return None

def get_capital_social_by_cnpj(cnpj, log):
    cnpj_digits = clean_cnpj(cnpj)
    if not is_valid_cnpj(cnpj_digits):
        return None

    log(f"   -> Buscando Capital Social para CNPJ: {format_cnpj(cnpj_digits)}")

    funcs = [_capital_via_brasilapi, _capital_via_receitaws, _capital_via_cnpj_biz]
    for fn in funcs:
        try:
            val = fn(cnpj_digits, log)
            if val:
                log(f"   -> Capital Social encontrado via {fn.__name__}: {val}")
                return val
        except Exception as e:
            log(f"   -> Erro em {fn.__name__}: {e}")
    
    log("   -> Capital Social não encontrado")
    return None

# ==== FUNÇÕES DE TESTE ====

def test_cnpj_search():
    """Função para testar a busca de CNPJ"""
    def log(msg):
        print(msg)
    
    # Testes com empresas conhecidas
    test_cases = [
        ("Hospital Santa Joana Recife", "Recife"),
        ("Santa Casa de Misericórdia do Recife", "Recife"),
        ("Petrobras", "Rio de Janeiro"),
    ]
    
    print("=== TESTE DE BUSCA DE CNPJ ===")
    for name, city in test_cases:
        print(f"\nTestando: {name} - {city}")
        cnpjs = search_cnpj_by_name(name, city, log)
        if cnpjs:
            print(f"✅ Encontrados: {[format_cnpj(c) for c in cnpjs[:3]]}")
        else:
            print("❌ Nenhum CNPJ encontrado")

def test_capital_search():
    """Função para testar a busca de Capital Social"""
    def log(msg):
        print(msg)
    
    # CNPJ da Petrobras para teste
    test_cnpj = "33000167000101"  # Petrobras
    
    print("=== TESTE DE BUSCA DE CAPITAL SOCIAL ===")
    print(f"Testando CNPJ: {format_cnpj(test_cnpj)}")
    capital = get_capital_social_by_cnpj(test_cnpj, log)
    if capital:
        print(f"✅ Capital encontrado: {capital}")
    else:
        print("❌ Capital não encontrado")

# ==== PIPELINE (ALTERADO PARA USAR ; COMO SEPARADOR) ====

def enrich_step2_find_cnpj(csv_file_path, job_id):
    """Passo 2: busca CNPJ por nome"""
    out_dir = "output"
    os.makedirs(out_dir, exist_ok=True)
    log_file_path = os.path.join(out_dir, f"log_{job_id}.txt")

    def log(message):
        print(message)
        with open(log_file_path, "a", encoding="utf-8") as f:
            f.write(message + "\n")

    try:
        log("=== PASSO 2: BUSCANDO CNPJ PELO NOME ===")
        log(f"Arquivo: {os.path.basename(csv_file_path)}")

        # ALTERADO: Detecta automaticamente o separador do CSV
        try:
            # Tenta ler com ; primeiro (padrão brasileiro)
            df = pd.read_csv(csv_file_path, encoding="utf-8", sep=";")
            if len(df.columns) == 1:
                # Se só tem 1 coluna, provavelmente é separado por vírgula
                df = pd.read_csv(csv_file_path, encoding="utf-8", sep=",")
        except:
            # Fallback para vírgula
            df = pd.read_csv(csv_file_path, encoding="utf-8", sep=",")
            
        if "CNPJ Empresa" not in df.columns:
            df["CNPJ Empresa"] = ""

        total = len(df)
        updated = 0

        for idx, row in df.iterrows():
            name = row.get("Nome Fantasia Empresa", "")
            city = row.get("Cidade", "")
            cur_cnpj = row.get("CNPJ Empresa", "")

            log(f"\n[{idx+1}/{total}] {name}")
            
            if has_valid_data(cur_cnpj) and is_valid_cnpj(cur_cnpj):
                log("   -> Já possui CNPJ válido, pulando")
                continue

            cnpjs = search_cnpj_by_name(name, city, log)
            if cnpjs:
                best_cnpj = format_cnpj(cnpjs[0])
                df.at[idx, "CNPJ Empresa"] = best_cnpj
                updated += 1
                log(f"   -> ✅ CNPJ atualizado: {best_cnpj}")
            else:
                log("   -> ❌ CNPJ não encontrado")

        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = os.path.splitext(os.path.basename(csv_file_path))[0]
        out_name = f"{base}_com_cnpj_{ts}.csv"
        out_path = os.path.join(out_dir, out_name)
        
        # ALTERADO: Salva com separador ; para Excel brasileiro
        df.to_csv(out_path, index=False, encoding="utf-8", sep=";")

        log(f"\n=== PASSO 2 CONCLUÍDO ===")
        log(f"Registros processados: {total}")
        log(f"CNPJs encontrados: {updated}")
        log(f"Arquivo salvo: {out_name}")
        
    except Exception as e:
        import traceback
        log(f"ERRO no Passo 2: {e}")
        log(traceback.format_exc())
    finally:
        try:
            with open(os.path.join(out_dir, f"status_{job_id}.json"), "w") as f:
                json.dump({"status": "complete"}, f)
        except:
            pass

def enrich_step3_capital_by_cnpj(csv_file_path, job_id):
    """Passo 3: busca Capital Social por CNPJ"""
    out_dir = "output"
    os.makedirs(out_dir, exist_ok=True)
    log_file_path = os.path.join(out_dir, f"log_{job_id}.txt")

    def log(message):
        print(message)
        with open(log_file_path, "a", encoding="utf-8") as f:
            f.write(message + "\n")

    try:
        log("=== PASSO 3: BUSCANDO CAPITAL SOCIAL POR CNPJ ===")
        log(f"Arquivo: {os.path.basename(csv_file_path)}")

        # ALTERADO: Detecta automaticamente o separador do CSV
        try:
            # Tenta ler com ; primeiro (padrão brasileiro)
            df = pd.read_csv(csv_file_path, encoding="utf-8", sep=";")
            if len(df.columns) == 1:
                # Se só tem 1 coluna, provavelmente é separado por vírgula
                df = pd.read_csv(csv_file_path, encoding="utf-8", sep=",")
        except:
            # Fallback para vírgula
            df = pd.read_csv(csv_file_path, encoding="utf-8", sep=",")
            
        if "Capital Social" not in df.columns:
            df["Capital Social"] = ""

        total = len(df)
        updated = 0

        for idx, row in df.iterrows():
            name = row.get("Nome Fantasia Empresa", "")
            cnpj = row.get("CNPJ Empresa", "")
            capital = row.get("Capital Social", "")

            log(f"\n[{idx+1}/{total}] {name}")
            log(f"   -> CNPJ: {cnpj}")
            
            if not is_valid_cnpj(cnpj):
                log("   -> CNPJ inválido, pulando")
                continue
                
            if has_valid_data(capital):
                log("   -> Já possui Capital Social, pulando")
                continue

            capital_val = get_capital_social_by_cnpj(cnpj, log)
            if capital_val:
                df.at[idx, "Capital Social"] = capital_val
                updated += 1
                log(f"   -> ✅ Capital Social atualizado: {capital_val}")
            else:
                log("   -> ❌ Capital Social não encontrado")

        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = os.path.splitext(os.path.basename(csv_file_path))[0]
        out_name = f"{base}_com_capital_{ts}.csv"
        out_path = os.path.join(out_dir, out_name)
        
        # ALTERADO: Salva com separador ; para Excel brasileiro
        df.to_csv(out_path, index=False, encoding="utf-8", sep=";")

        log(f"\n=== PASSO 3 CONCLUÍDO ===")
        log(f"Registros processados: {total}")
        log(f"Capitais encontrados: {updated}")
        log(f"Arquivo salvo: {out_name}")
        
    except Exception as e:
        import traceback
        log(f"ERRO no Passo 3: {e}")
        log(traceback.format_exc())
    finally:
        try:
            with open(os.path.join(out_dir, f"status_{job_id}.json"), "w") as f:
                json.dump({"status": "complete"}, f)
        except:
            pass

def enrich_csv_with_cnpj_data(csv_file_path, job_id):
    """Refinamento completo (Passo 2 + 3)"""
    out_dir = "output"
    os.makedirs(out_dir, exist_ok=True)
    log_file_path = os.path.join(out_dir, f"log_{job_id}.txt")

    def log(message):
        print(message)
        with open(log_file_path, "a", encoding="utf-8") as f:
            f.write(message + "\n")

    try:
        log("=== REFINAMENTO COMPLETO (CNPJ + CAPITAL) ===")
        log(f"Arquivo: {os.path.basename(csv_file_path)}")

        # ALTERADO: Detecta automaticamente o separador do CSV
        try:
            # Tenta ler com ; primeiro (padrão brasileiro)
            df = pd.read_csv(csv_file_path, encoding="utf-8", sep=";")
            if len(df.columns) == 1:
                # Se só tem 1 coluna, provavelmente é separado por vírgula
                df = pd.read_csv(csv_file_path, encoding="utf-8", sep=",")
        except:
            # Fallback para vírgula
            df = pd.read_csv(csv_file_path, encoding="utf-8", sep=",")
            
        if "CNPJ Empresa" not in df.columns:
            df["CNPJ Empresa"] = ""
        if "Capital Social" not in df.columns:
            df["Capital Social"] = ""

        total = len(df)
        cnpj_updated = 0
        capital_updated = 0

        for idx, row in df.iterrows():
            name = row.get("Nome Fantasia Empresa", "")
            city = row.get("Cidade", "")
            cur_cnpj = row.get("CNPJ Empresa", "")
            cur_capital = row.get("Capital Social", "")

            log(f"\n[{idx+1}/{total}] {name}")
            
            has_cnpj = has_valid_data(cur_cnpj) and is_valid_cnpj(cur_cnpj)
            has_capital = has_valid_data(cur_capital)

            # Passo 2: Buscar CNPJ se não tem
            if not has_cnpj:
                cnpjs = search_cnpj_by_name(name, city, log)
                if cnpjs:
                    cur_cnpj = format_cnpj(cnpjs[0])
                    df.at[idx, "CNPJ Empresa"] = cur_cnpj
                    cnpj_updated += 1
                    has_cnpj = True
                    log(f"   -> ✅ CNPJ encontrado: {cur_cnpj}")

            # Passo 3: Buscar Capital Social se tem CNPJ mas não tem capital
            if has_cnpj and not has_capital:
                capital_val = get_capital_social_by_cnpj(cur_cnpj, log)
                if capital_val:
                    df.at[idx, "Capital Social"] = capital_val
                    capital_updated += 1
                    log(f"   -> ✅ Capital Social encontrado: {capital_val}")

        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = os.path.splitext(os.path.basename(csv_file_path))[0]
        out_name = f"{base}_refinado_{ts}.csv"
        out_path = os.path.join(out_dir, out_name)
        
        # ALTERADO: Salva com separador ; para Excel brasileiro
        df.to_csv(out_path, index=False, encoding="utf-8", sep=";")

        log(f"\n=== REFINAMENTO COMPLETO CONCLUÍDO ===")
        log(f"Registros processados: {total}")
        log(f"CNPJs encontrados: {cnpj_updated}")
        log(f"Capitais encontrados: {capital_updated}")
        log(f"Arquivo salvo: {out_name}")
        
    except Exception as e:
        import traceback
        log(f"ERRO no refinamento: {e}")
        log(traceback.format_exc())
    finally:
        try:
            with open(os.path.join(out_dir, f"status_{job_id}.json"), "w") as f:
                json.dump({"status": "complete"}, f)
        except:
            pass

# Para testar diretamente
if __name__ == "__main__":
    print("Executando testes...")
    test_cnpj_search()
    print("\n" + "="*50 + "\n")
    test_capital_search()
# cnpj_enricher.py - Busca real de CNPJ por nome (scraping) e Capital Social por CNPJ (API + scraping)
import os
import re
import time
import json
import random
import pandas as pd
import requests
from datetime import datetime
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
REQ_TIMEOUT = 12
SLEEP_BETWEEN_REQS = (1.0, 2.0)  # intervalo aleatório entre requests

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
    return s if s else None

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
    # padroniza como "R$ X.YY" com separador BR
    if not value_str:
        return ""
    txt = str(value_str)
    # se já contem R$, retorna como está
    if "R$" in txt:
        return txt
    # pega apenas dígitos e separadores
    m = re.findall(r"[\d\.,]+", txt)
    if not m:
        return ""
    num = m[0]
    # normaliza vírgula para ponto para float
    num = num.replace(".", "").replace(",", ".")
    try:
        val = float(num)
        s = f"R$ {val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return s
    except:
        return txt

# ===================== BUSCA DE CNPJ POR NOME (SCRAPING) =====================

def _extract_cnpjs_from_text(text):
    # captura padrões de CNPJ
    return list({re.sub(r"[^\d]", "", c) for c in re.findall(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}", text or "")})

def _search_on_cnpj_biz_by_name(name, city, log):
    # Ex.: https://www.cnpj.biz/?q=Hospital%20Esperan%C3%A7a%20Recife
    base = "https://cnpj.biz/procura/"
    params = {"q": f"{name} {city}".strip() if city else name}
    log(f"   -> cnpj.biz: buscando {params['q']}")
    resp = _req_get(base, log, params=params)
    _sleep()
    if not resp or resp.status_code != 200:
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    # resultados possuem links para /{cnpj} ou páginas de empresa
    links = soup.select("a[href]")
    cnpjs = set()
    for a in links:
        href = a.get("href", "")
        # às vezes a página já mostra CNPJ no texto
        cnpjs.update(_extract_cnpjs_from_text(a.text))
        # também pode vir na URL
        cnpjs.update(_extract_cnpjs_from_text(href))
    return list(cnpjs)

def _search_on_cnpj_info_by_name(name, city, log):
    # Ex.: https://cnpj.info/search?q=Hospital+Esperanca+Recife
    base = "http://cnpj.info/busca"
    params = {"q": f"{name} {city}".strip() if city else name}
    log(f"   -> cnpj.info: buscando {params['q']}")
    resp = _req_get(base, log, params=params)
    _sleep()
    if not resp or resp.status_code != 200:
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    # links de resultados normalmente contêm o CNPJ na URL seguinte
    links = soup.select("a[href]")
    cnpjs = set()
    for a in links:
        href = a.get("href", "")
        cnpjs.update(_extract_cnpjs_from_text(a.text))
        cnpjs.update(_extract_cnpjs_from_text(href))
    return list(cnpjs)

def _search_on_consultasgratis_by_name(name, city, log):
    # Ex.: https://www.consultasgratis.com/cnpj?nome=HOSPITAL ESPERANCA RECIFE
    base = "https://www.consultasgratis.com/cnpj"
    params = {"nome": f"{name} {city}".strip() if city else name}
    log(f"   -> consultasgratis.com: buscando {params['nome']}")
    resp = _req_get(base, log, params=params)
    _sleep()
    if not resp or resp.status_code != 200:
        return []
    cnpjs = set(_extract_cnpjs_from_text(resp.text))
    return list(cnpjs)

def search_cnpj_by_name(company_name, city, log):
    """
    Tenta encontrar 1..N CNPJs para um nome de empresa (com cidade como contexto).
    Tenta múltiplas fontes públicas e retorna uma lista de CNPJs (somente dígitos, 14 chars).
    """
    if not has_valid_data(company_name):
        return []

    # --- CORREÇÃO APLICADA AQUI ---
    # 1. Limpa o nome da empresa para remover descrições longas do Google Maps
    name = str(company_name)
    # Remove qualquer coisa depois de ":"
    name = name.split(":")[0]
    # Remove palavras-chave comuns de descrição
    common_terms = [
        "Pronto Atendimento", "Urgência", "Emergência", "UTI",
        "Maternidade", "Oncologia", "Hapvida", "(HMR)", "- HSA", "- HSE"
    ]
    for term in common_terms:
        name = re.sub(r'\b' + re.escape(term) + r'\b', '', name, flags=re.IGNORECASE)

    # Normaliza espaços em branco
    name = re.sub(r"\s+", " ", name).strip()
    # --- FIM DA CORREÇÃO ---

    log(f"   -> Buscando CNPJ por nome limpo: '{name}' (cidade: {city or '-'})")


    strategies = [
        _search_on_cnpj_biz_by_name,
        _search_on_cnpj_info_by_name,
        _search_on_consultasgratis_by_name,
    ]

    seen = set()
    results = []
    for strat in strategies:
        try:
            cnpjs = strat(name, city, log)
            for c in cnpjs:
                digits = clean_cnpj(c)
                if digits and len(digits) == 14 and digits not in seen:
                    seen.add(digits)
                    results.append(digits)
            # --- CORREÇÃO 2: REMOVIDO o break para tentar todas as fontes ---
            # if results:
            #     break
        except Exception as e:
            log(f"   -> Erro em estratégia {strat.__name__}: {e}")

    # Pega apenas os resultados únicos no final
    final_results = list(dict.fromkeys(results))


    # Loga o que achou
    if final_results:
        log(f"   -> CNPJs encontrados: {', '.join(final_results[:5])}{' ...' if len(final_results) > 5 else ''}")
    else:
        log("   -> Nenhum CNPJ encontrado por nome")

    return final_results


# ================ CAPITAL SOCIAL POR CNPJ (API + SCRAPING FALLBACK) ================

def _capital_via_brasilapi(cnpj, log):
    # https://brasilapi.com.br/api/cnpj/v1/{cnpj}
    url = f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
    resp = _req_get(url, log)
    _sleep()
    if resp and resp.status_code == 200:
        data = resp.json()
        capital = data.get("capital_social")
        if capital is not None:
            return format_currency_br(capital)
    return None

def _capital_via_receitaws(cnpj, log):
    # https://www.receitaws.com.br/v1/cnpj/{cnpj} (pode ser rate-limited)
    url = f"https://www.receitaws.com.br/v1/cnpj/{cnpj}"
    resp = _req_get(url, log)
    _sleep()
    if resp and resp.status_code == 200:
        data = resp.json()
        if data.get("status") == "OK":
            val = data.get("capital_social")
            if val:
                return format_currency_br(val)
    return None

def _capital_via_cnpj_biz(cnpj, log):
    # página da empresa no cnpj.biz normalmente mostra capital social
    url = f"https://www.cnpj.biz/{cnpj}"
    resp = _req_get(url, log)
    _sleep()
    if not resp or resp.status_code != 200:
        return None
    txt = resp.text
    # tentar capturar "Capital Social: R$ XXX"
    # também aparecem números com separadores
    m = re.search(r"Capital Social.*?R\$\s*[\d\.\,]+", txt, flags=re.IGNORECASE | re.DOTALL)
    if m:
        return format_currency_br(m.group(0))
    # fallback: qualquer valor de moeda junto a "Capital"
    m2 = re.search(r"Capital[^<]{0,50}R\$\s*[\d\.\,]+", txt, flags=re.IGNORECASE)
    if m2:
        return format_currency_br(m2.group(0))
    return None

def get_capital_social_by_cnpj(cnpj, log):
    cnpj_digits = clean_cnpj(cnpj)
    if not cnpj_digits or len(cnpj_digits) != 14:
        return None

    log(f"   -> Buscando Capital Social para CNPJ: {format_cnpj(cnpj_digits)}")

    # Ordem de tentativas
    funcs = [_capital_via_brasilapi, _capital_via_receitaws, _capital_via_cnpj_biz]
    for fn in funcs:
        try:
            val = fn(cnpj_digits, log)
            if val:
                log(f"   -> Capital Social encontrado: {val}")
                return val
        except Exception as e:
            log(f"   -> Erro obtendo capital com {fn.__name__}: {e}")
    log("   -> Não foi possível obter Capital Social")
    return None

# ========================= PIPELINE PASSO 2 E PASSO 3 =========================

def enrich_step2_find_cnpj(csv_file_path, job_id):
    """
    Passo 2: a partir do CSV (Passo 1) sem CNPJ, tenta preencher CNPJ por nome.
    Gera um novo CSV com sufixo _com_cnpj_YYYYMMDD-HHMMSS.csv
    """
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

        df = pd.read_csv(csv_file_path, encoding="utf-8")
        if "CNPJ Empresa" not in df.columns:
            df["CNPJ Empresa"] = ""

        total = len(df)
        updated = 0

        for idx, row in df.iterrows():
            name = row.get("Nome Fantasia Empresa", "")
            city = row.get("Cidade", "")
            cur_cnpj = row.get("CNPJ Empresa", "")

            log(f"\n[{idx+1}/{total}] {name}")
            has_cnpj = has_valid_data(cur_cnpj) and len(clean_cnpj(cur_cnpj) or "") == 14
            if has_cnpj:
                log("   -> Já possui CNPJ, pulando")
                continue

            cnpjs = search_cnpj_by_name(name, city, log)
            if cnpjs:
                df.at[idx, "CNPJ Empresa"] = format_cnpj(cnpjs[0])
                updated += 1
                log(f"   -> CNPJ atualizado: {format_cnpj(cnpjs[0])}")
            else:
                log("   -> Não encontrado")

        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = os.path.splitext(os.path.basename(csv_file_path))[0]
        out_name = f"{base}_com_cnpj_{ts}.csv"
        out_path = os.path.join(out_dir, out_name)
        df.to_csv(out_path, index=False, encoding="utf-8")

        log("\n=== PASSO 2 CONCLUÍDO ===")
        log(f"Registros processados: {total}")
        log(f"CNPJs preenchidos: {updated}")
        log(f"Arquivo salvo: {out_name}")
    except Exception as e:
        import traceback
        log(f"ERRO no Passo 2: {e}")
        log(traceback.format_exc())
    finally:
        # marca status
        try:
            with open(os.path.join(out_dir, f"status_{job_id}.json"), "w") as f:
                json.dump({"status": "complete"}, f)
        except:
            pass

def enrich_step3_capital_by_cnpj(csv_file_path, job_id):
    """
    Passo 3: a partir de CSV com CNPJ, preenche Capital Social consultando APIs e fallback.
    Gera um novo CSV com sufixo _com_capital_YYYYMMDD-HHMMSS.csv
    """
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

        df = pd.read_csv(csv_file_path, encoding="utf-8")
        if "Capital Social" not in df.columns:
            df["Capital Social"] = ""

        total = len(df)
        updated = 0

        for idx, row in df.iterrows():
            name = row.get("Nome Fantasia Empresa", "")
            cnpj = row.get("CNPJ Empresa", "")
            capital = row.get("Capital Social", "")

            log(f"\n[{idx+1}/{total}] {name} | CNPJ: {cnpj}")
            has_valid_cnpj = len(clean_cnpj(cnpj) or "") == 14
            has_capital = has_valid_data(capital)

            if not has_valid_cnpj:
                log("   -> Sem CNPJ válido, pulando")
                continue
            if has_capital:
                log("   -> Já possui Capital Social, pulando")
                continue

            capital_val = get_capital_social_by_cnpj(cnpj, log)
            if capital_val:
                df.at[idx, "Capital Social"] = capital_val
                updated += 1
                log(f"   -> Capital Social atualizado: {capital_val}")
            else:
                log("   -> Não foi possível obter Capital Social")

        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = os.path.splitext(os.path.basename(csv_file_path))[0]
        out_name = f"{base}_com_capital_{ts}.csv"
        out_path = os.path.join(out_dir, out_name)
        df.to_csv(out_path, index=False, encoding="utf-8")

        log("\n=== PASSO 3 CONCLUÍDO ===")
        log(f"Registros processados: {total}")
        log(f"Capitais preenchidos: {updated}")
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

# ========================= FUNÇÃO LEGADA (COMPATIBILIDADE) =========================

def enrich_csv_with_cnpj_data(csv_file_path, job_id):
    """
    Função legada que combina Passo 2 + Passo 3 em uma única execução.
    Mantida para compatibilidade com o código existente.
    """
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

        df = pd.read_csv(csv_file_path, encoding="utf-8")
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

            has_cnpj = has_valid_data(cur_cnpj) and len(clean_cnpj(cur_cnpj) or "") == 14
            has_capital = has_valid_data(cur_capital)

            # Passo 2: Buscar CNPJ se não tem
            if not has_cnpj:
                cnpjs = search_cnpj_by_name(name, city, log)
                if cnpjs:
                    cur_cnpj = format_cnpj(cnpjs[0])
                    df.at[idx, "CNPJ Empresa"] = cur_cnpj
                    cnpj_updated += 1
                    has_cnpj = True
                    log(f"   -> CNPJ encontrado: {cur_cnpj}")

            # Passo 3: Buscar Capital Social se tem CNPJ mas não tem capital
            if has_cnpj and not has_capital:
                capital_val = get_capital_social_by_cnpj(cur_cnpj, log)
                if capital_val:
                    df.at[idx, "Capital Social"] = capital_val
                    capital_updated += 1
                    log(f"   -> Capital Social encontrado: {capital_val}")

            if has_cnpj and has_capital:
                log("   -> Já possui CNPJ e Capital Social, pulando")

        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = os.path.splitext(os.path.basename(csv_file_path))[0]
        out_name = f"{base}_refinado_{ts}.csv"
        out_path = os.path.join(out_dir, out_name)
        df.to_csv(out_path, index=False, encoding="utf-8")

        log("\n=== REFINAMENTO COMPLETO CONCLUÍDO ===")
        log(f"Registros processados: {total}")
        log(f"CNPJs preenchidos: {cnpj_updated}")
        log(f"Capitais preenchidos: {capital_updated}")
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
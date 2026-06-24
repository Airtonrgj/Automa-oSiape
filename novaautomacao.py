"""
SIAPE - Automação Multi-Órgão com Processamento Paralelo
Suporte Híbrido: Google Chrome e Brave Browser (Com Anti-Sandbox Linux)
=======================================================================
Cada órgão abre em um navegador separado e roda ao mesmo tempo.
O arquivo final une tudo, adicionando coluna 'Orgao' se ela não existir.
"""

import os
import time
import re
import glob
import shutil
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException

# ══════════════════════════════════════════════════════════
#  CONFIGURAÇÕES
# ══════════════════════════════════════════════════════════
USUARIO = ""
SENHA   = ""
ANO     = ""

# Lista de órgãos para processar em paralelo
# Tem que ser OBRIGATORIAMENTE o nome exato como aparece na pesquisa do SIAPE
ORGAOS = [
    "SEDUC"
]


# Quantos navegadores abrir ao mesmo tempo
# Cuidado: cada navegador consome bastante RAM (~300-500MB)
# Recomendado: no máximo 4 ao mesmo tempo
MAX_PARALELO = 3

NAVEGADOR = "auto"  # "auto", "brave" ou "chrome"

URL_LOGIN = (
    "https://siape.sead.pi.gov.br/sso/login"
    "?service=https%3A%2F%2Fsiape.sead.pi.gov.br%2Fadm%2Flogin%2Fcas"
)
URL_RELATORIO_TEMPLATE = (
    "https://siape.sead.pi.gov.br/org/{slug}/esocial/envio/relatorio-de-status"
)

MESES = [
    "01-Janeiro", "02-Fevereiro", "03-Março",
    "04-Abril",   "05-Maio",      "06-Junho",
    "07-Julho",   "08-Agosto",    "09-Setembro",
    "10-Outubro", "11-Novembro",  "12-Dezembro",
]

BASE_DIR      = os.path.dirname(os.path.abspath(__file__))
PASTA_PROJETO = os.path.join(BASE_DIR, "downloads")
os.makedirs(PASTA_PROJETO, exist_ok=True)

# Pasta temporária base — cada órgão ganha uma subpasta própria para não misturar downloads
PASTA_TEMP_BASE = os.path.join(os.path.expanduser("~"), "Downloads", "siape_temp")
os.makedirs(PASTA_TEMP_BASE, exist_ok=True)

# ══════════════════════════════════════════════════════════
#  SETUP DO DRIVER
# ══════════════════════════════════════════════════════════
def iniciar_driver(pasta_temp_orgao: str):
    """Cria um driver isolado com pasta de download exclusiva para o órgão."""
    options = Options()
    options.add_experimental_option("prefs", {
        "download.default_directory": pasta_temp_orgao,
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "plugins.always_open_pdf_externally": True,
        "safebrowsing.enabled": False,
    })
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    escolha = NAVEGADOR.lower()
    usar_brave = False

    if escolha in ["auto", "brave"]:
        caminhos_brave = [
            "/usr/bin/brave-browser",
            "/usr/bin/brave",
            "/var/lib/flatpak/exports/bin/com.brave.Browser",
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
        for caminho in caminhos_brave:
            if os.path.exists(caminho):
                options.binary_location = caminho
                usar_brave = True
                break

    if not usar_brave and escolha != "brave":
        pass  # Chrome padrão

    driver = webdriver.Chrome(options=options)
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    })
    return driver

# ══════════════════════════════════════════════════════════
#  FUNÇÕES DE NAVEGAÇÃO (idênticas ao original, sem estado global)
# ══════════════════════════════════════════════════════════
def fazer_login(driver, wait):
    driver.get(URL_LOGIN)
    time.sleep(1)

    campo_user = wait.until(EC.element_to_be_clickable((By.ID, "username")))
    campo_user.clear()
    campo_user.send_keys(USUARIO)

    campo_pass = wait.until(EC.element_to_be_clickable((By.ID, "password")))
    campo_pass.clear()
    campo_pass.send_keys(SENHA)

    try:
        btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button[name='submit']")))
    except TimeoutException:
        btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "input[type='submit']")))

    driver.execute_script("arguments[0].click();", btn)
    wait.until(lambda d: "login" not in d.current_url.lower())


def selecionar_orgao(driver, wait, orgao):
    driver.get("https://siape.sead.pi.gov.br/org/default/empresa/empresa/selecionar-empresa")

    xpath_campo = "//input[@name='empresa' or @placeholder='Empresa']"
    campo = wait.until(EC.presence_of_element_located((By.XPATH, xpath_campo)))
    campo.clear()
    campo.send_keys(orgao)

    xpath_btn = "//button[@type='submit' and contains(@class, 'btn-secondary')]"
    driver.find_element(By.XPATH, xpath_btn).click()
    time.sleep(2)

    try:
        xpath_link = (
            f"//table/tbody/tr[.//td[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ',"
            f" 'abcdefghijklmnopqrstuvwxyz'), '{orgao.lower()}')]]//a"
        )
        try:
            link_orgao = wait.until(EC.element_to_be_clickable((By.XPATH, xpath_link)))
        except TimeoutException:
            link_orgao = wait.until(EC.element_to_be_clickable((By.XPATH, "//table/tbody/tr[1]//a")))

        driver.execute_script("arguments[0].click();", link_orgao)
        time.sleep(2)
    except TimeoutException:
        raise Exception(f"Nenhum resultado encontrado para '{orgao}'.")

    url_atual = driver.current_url
    match = re.search(r"/org/([^/]+)/", url_atual)
    if not match:
        raise Exception(f"Não foi possível extrair o slug da URL: {url_atual}")
    slug = match.group(1)
    if slug.lower() in ("default", ):
        raise Exception(f"Slug inválido '{slug}' para órgão '{orgao}'. URL: {url_atual}")
    return slug


def ir_para_relatorio(driver, slug):
    url = URL_RELATORIO_TEMPLATE.format(slug=slug)
    driver.get(url)
    time.sleep(2)
    if "relatorio-de-status" not in driver.current_url.lower():
        raise Exception(f"Não acessou relatório. URL atual: {driver.current_url}")


def aguardar_arquivo_baixar(pasta, timeout=120):
    inicio = time.time()
    arquivos_antes = set(os.listdir(pasta))

    while time.time() - inicio < timeout:
        arquivos_depois = set(os.listdir(pasta))
        novos = arquivos_depois - arquivos_antes
        baixando = [f for f in novos if f.endswith((".crdownload", ".tmp"))]
        prontos  = [f for f in novos if not f.endswith((".crdownload", ".tmp"))]
        if prontos and not baixando:
            return os.path.join(pasta, prontos[0])
        time.sleep(1)

    raise TimeoutError("Arquivo não apareceu na pasta a tempo.")


def baixar_mes(driver, wait, mes, ano, orgao, pasta_temp):
    btn_novo = wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@href, 'iniciar-novo')]")))
    driver.execute_script("arguments[0].click();", btn_novo)
    time.sleep(1.5)

    btn_dropdown = wait.until(EC.element_to_be_clickable((By.XPATH, "//button[@data-id]")))
    btn_dropdown.click()
    time.sleep(1)

    opcao_mes = wait.until(EC.element_to_be_clickable(
        (By.XPATH, f"//span[contains(text(), '{mes}')] | //a[contains(text(), '{mes}')]")
    ))
    driver.execute_script("arguments[0].click();", opcao_mes)

    campo_ano = driver.find_element(By.XPATH, "//input[contains(@name, 'no') or contains(@placeholder, 'Ano')]")
    campo_ano.clear()
    campo_ano.send_keys(ano)

    btn_iniciar = driver.find_element(
        By.XPATH,
        "//button[contains(text(), 'Iniciar') and not(contains(text(), 'Novo'))] | //input[@value='Iniciar']"
    )
    driver.execute_script("arguments[0].click();", btn_iniciar)

    try:
        xpath_modal = "//a[@id='vobys-form-confirmation-save' or contains(text(), 'Sim, confirmo')]"
        modal_btn = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.XPATH, xpath_modal)))
        driver.execute_script("arguments[0].click();", modal_btn)
    except TimeoutException:
        pass

    xpath_download = (
        "//a[contains(@href, 'download') or contains(@href, 'Excel') or contains(@href, 'Relatorio')] | "
        "//a[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'baixar')] | "
        "//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'baixar')]"
    )
    btn_download = WebDriverWait(driver, 120).until(EC.element_to_be_clickable((By.XPATH, xpath_download)))
    driver.execute_script("arguments[0].click();", btn_download)

    caminho_temp = aguardar_arquivo_baixar(pasta_temp)
    novo_nome = os.path.join(PASTA_PROJETO, f"relatorio_{orgao}_{mes}_{ano}.xlsx")

    if os.path.exists(novo_nome):
        os.remove(novo_nome)
    shutil.move(caminho_temp, novo_nome)
    return novo_nome

# ══════════════════════════════════════════════════════════
#  WORKER — processa UM órgão do início ao fim
# ══════════════════════════════════════════════════════════
def processar_orgao(orgao: str) -> dict:
    """
    Abre um navegador próprio, faz login, baixa todos os meses do órgão
    e devolve um dicionário com o resultado.
    """
    # Pasta de download exclusiva para este órgão (evita cruzamento de arquivos)
    pasta_temp = os.path.join(PASTA_TEMP_BASE, orgao.lower())
    os.makedirs(pasta_temp, exist_ok=True)

    # Limpa sobras de execuções anteriores
    for lixo in glob.glob(os.path.join(pasta_temp, "*")):
        try:
            os.remove(lixo)
        except Exception:
            pass

    driver = iniciar_driver(pasta_temp)
    wait   = WebDriverWait(driver, 15)
    erros  = []

    print(f"\n[{orgao}] 🚀 Iniciando...")

    try:
        fazer_login(driver, wait)
        print(f"[{orgao}] ✅ Login OK")

        slug = selecionar_orgao(driver, wait, orgao)
        print(f"[{orgao}] ✅ Órgão selecionado | slug: {slug}")

        ir_para_relatorio(driver, slug)

        for mes in MESES:
            try:
                arquivo = baixar_mes(driver, wait, mes, ANO, orgao, pasta_temp)
                print(f"[{orgao}] ✅ {mes} → {os.path.basename(arquivo)}")
                ir_para_relatorio(driver, slug)
            except Exception as e:
                msg = f"[{orgao}] ❌ Erro em {mes}: {e}"
                print(msg)
                erros.append(msg)
                try:
                    ir_para_relatorio(driver, slug)
                except Exception:
                    pass

    except Exception as e:
        msg = f"[{orgao}] 💀 Erro fatal: {e}"
        print(msg)
        erros.append(msg)

    finally:
        print(f"[{orgao}] 🔒 Encerrando navegador...")
        try:
            driver.quit()
        except Exception:
            pass

    return {"orgao": orgao, "erros": erros}

# ══════════════════════════════════════════════════════════
#  CONSOLIDAÇÃO FINAL
# ══════════════════════════════════════════════════════════
# Colunas que o SIAPE já costuma incluir com o nome do órgão
# (inspeção empírica — ajuste se necessário)
COLUNAS_ORGAO_EXISTENTES = {"orgao", "órgão", "orgão", "empresa", "organ"}

def unificar_planilhas():
    print("\n🔀 Juntando todos os arquivos em um só...")

    todos_arquivos = glob.glob(os.path.join(PASTA_PROJETO, "*.xlsx"))
    arquivos = [f for f in todos_arquivos if "ARQUIVO_FINAL_UNIDO" not in f]

    if not arquivos:
        print("⚠️ Nenhum arquivo encontrado para juntar.")
        return

    lista_dfs = []

    for arquivo in arquivos:
        nome = os.path.basename(arquivo)
        df   = None

        # Extrai o nome do órgão a partir do nome do arquivo (relatorio_ADH_01-Janeiro_2025.xlsx)
        partes = nome.replace(".xlsx", "").split("_")
        orgao_arquivo = partes[1].upper() if len(partes) >= 2 else "DESCONHECIDO"

        try:
            df = pd.read_excel(arquivo, engine="openpyxl")
        except Exception:
            try:
                tabelas = pd.read_html(arquivo, thousands=".", decimal=",")
                df = tabelas[0]
            except Exception:
                try:
                    df = pd.read_csv(arquivo, sep=";", encoding="latin1")
                except Exception as e:
                    print(f"   ❌ Não consegui ler {nome}: {e}")
                    continue

        if df is not None:
            # Verifica se já existe coluna de órgão no arquivo
            colunas_lower = {c.strip().lower() for c in df.columns}
            ja_tem_coluna = bool(colunas_lower & COLUNAS_ORGAO_EXISTENTES)

            if not ja_tem_coluna:
                # Insere coluna 'Orgao' como primeira coluna
                df.insert(0, "Orgao", orgao_arquivo)
                print(f"   ✅ {nome} ({len(df)} linhas) — coluna 'Orgao' adicionada")
            else:
                print(f"   ✅ {nome} ({len(df)} linhas) — coluna de órgão já existia")

            lista_dfs.append(df)

    if lista_dfs:
        df_final = pd.concat(lista_dfs, ignore_index=True)
        arquivo_final = os.path.join(
            PASTA_PROJETO, f"ARQUIVO_FINAL_UNIDO_TODOS_{ANO}.xlsx"
        )
        df_final.to_excel(arquivo_final, index=False)
        print(f"\n🎉 Arquivo final gerado: {os.path.basename(arquivo_final)}")
        print(f"📊 Total de linhas: {len(df_final)}")
    else:
        print("⚠️ Nenhum arquivo foi lido com sucesso.")

# ══════════════════════════════════════════════════════════
#  FLUXO PRINCIPAL
# ══════════════════════════════════════════════════════════
if __name__ == "__main__":
    print(f"🏁 Processando {len(ORGAOS)} órgão(s) com até {MAX_PARALELO} em paralelo...\n")

    resultados = []

    # ThreadPoolExecutor: cada órgão roda em uma thread separada com seu próprio driver
    with ThreadPoolExecutor(max_workers=MAX_PARALELO) as executor:
        futuros = {executor.submit(processar_orgao, orgao): orgao for orgao in ORGAOS}

        for futuro in as_completed(futuros):
            orgao = futuros[futuro]
            try:
                resultado = futuro.result()
                resultados.append(resultado)
            except Exception as e:
                print(f"[{orgao}] 💀 Exceção não capturada: {e}")
                resultados.append({"orgao": orgao, "erros": [str(e)]})

    # Resumo final
    print("\n" + "═" * 50)
    print("📋 RESUMO DA EXECUÇÃO")
    print("═" * 50)
    for r in resultados:
        status = "✅ OK" if not r["erros"] else f"⚠️ {len(r['erros'])} erro(s)"
        print(f"  {r['orgao']:15} → {status}")
        for erro in r["erros"]:
            print(f"      {erro}")

    # Une tudo
    unificar_planilhas()

    print("\n✅ Tudo concluído!")
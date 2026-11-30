# Consulta os datasets do workspace configurado e salva seus metadados.
# O arquivo datasets_powerbi.json descreve os modelos; não contém a consolidação das tabelas.

import requests
import json
import socket
import datetime
import time
import os
import dotenv
import logging

# Localiza entradas e saídas a partir do script, independentemente da pasta atual do terminal.
DIRETORIO_PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRETORIO_METADADOS = os.path.join(DIRETORIO_PROJETO, "dados", "autenticacao_e_metadados")
DIRETORIO_LOGS = os.path.join(DIRETORIO_PROJETO, "logs")

dotenv.load_dotenv(os.path.join(DIRETORIO_PROJETO, "configuracoes", ".env"))

# INFO e níveis superiores são enviados ao terminal e ao app.log, que recebe novas linhas por acréscimo.
logger = logging.getLogger("app")
logger.setLevel(logging.INFO)

# Evita duplicar mensagens ao reutilizar o mesmo logger no processo.
if not logger.handlers:
    formatter = logging.Formatter(
        '%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%d/%m/%Y %H:%M:%S'
    )

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    os.makedirs(DIRETORIO_LOGS, exist_ok=True)
    file_handler = logging.FileHandler(os.path.join(DIRETORIO_LOGS, "app.log"), encoding='utf-8')
    file_handler.setFormatter(formatter)

    logger.addHandler(stream_handler)
    logger.addHandler(file_handler)

logger.propagate = False

timeinternet = 25

# Testa uma conexão TCP ao DNS público; não valida autenticação nem disponibilidade do Power BI.
def verificar_conexao_net(timeout=5):
    try:
        socket.create_connection(("8.8.8.8", 53), timeout=timeout)
        return True
    except OSError:
        return False

# Aguarda conectividade e emite WARNING a cada tentativa malsucedida, com intervalo de 25 segundos.
def aguardar_conexao_net():
    while not verificar_conexao_net():
        agora = datetime.datetime.now().strftime('%H:%M:%S')
        logger.warning(f"[{agora}] Sem conexão com a internet. Verificando novamente em {timeinternet} segundos...")
        time.sleep(timeinternet)

# Lê o token salvo e consulta os datasets do workspace; registra falhas HTTP no logger.
def consulta_conjuntos():

    nome_grupo = "Benchmarking Demonstrativo"
    id_grupo = "22222222-2222-4222-8222-222222222222"

    caminho_arquivo = os.path.join(DIRETORIO_METADADOS, "token_acesso.json")

    with open(caminho_arquivo, 'r', encoding='utf-8') as arquivo:
        dados = json.load(arquivo)
        access_token = dados.get("access_token")

    logger.info(f"Salvando o arquivo '{nome_grupo}'...")

    url = f"https://api.powerbi.com/v1.0/myorg/groups/{id_grupo}/datasets"

    headers = {
        "Authorization": f"Bearer {access_token}"
    }

    aguardar_conexao_net()

    response = requests.get(url, headers=headers, timeout=35)

    if response.status_code == 200:

        data = response.json()

        pasta_destino1 = DIRETORIO_METADADOS
        os.makedirs(pasta_destino1, exist_ok=True)
        output_path = os.path.join(pasta_destino1,"datasets_powerbi.json")
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump({"rows": data}, f, ensure_ascii=False, indent=4)
        logger.info(f"Arquivo salvo em: {output_path}")

    else:

        logger.error(f"Erro: {response.status_code}")
        logger.error(response.text)

consulta_conjuntos()

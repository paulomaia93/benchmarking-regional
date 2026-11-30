# Autentica com MSAL e salva o token usado por get_groups.py, get_datasets.py
# e push_dataset.py em dados/autenticacao_e_metadados/token_acesso.json.

import msal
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

# Obtém o token com aplicação e usuário/senha; salva o resultado ou registra o motivo da falha.
def obter_token_msal():

    tenant_id = os.getenv('tenant')
    client_id = os.getenv('client')
    client_secret = os.getenv('secret')
    username = os.getenv('user')
    password = os.getenv('pass')

    if not tenant_id or not client_id or not client_secret or not username or not password:
        logger.error("Verifique as variáveis de ambiente. Algumas estão ausentes.")
        return None

    scopes = ['https://analysis.windows.net/powerbi/api/.default']
    auth_url = f'https://login.microsoftonline.com/{tenant_id}'

    aguardar_conexao_net()

    app = msal.ConfidentialClientApplication(
        client_id,
        authority=auth_url,
        client_credential=client_secret
    )

    result = app.acquire_token_by_username_password(
        username,
        password,
        scopes=scopes
    )

    if "access_token" in result:
        token = result["access_token"]

        pasta_json = DIRETORIO_METADADOS
        os.makedirs(pasta_json, exist_ok=True)

        caminho_arquivo = os.path.join(pasta_json, "token_acesso.json")

        with open(caminho_arquivo, 'w', encoding='utf-8') as f:
            json.dump({"access_token": token}, f, ensure_ascii=False, indent=4)

        logger.info(f"Token salvo com sucesso em {caminho_arquivo}")
        return token
    else:

        logger.error("Erro ao obter o token: %s", result.get("error_description"))
        logger.error("Código do erro: %s", result.get("error"))
        logger.debug("Detalhes do erro: %s", result)
        return None

obter_token_msal()

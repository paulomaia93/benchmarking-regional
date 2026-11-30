# Pipeline de benchmarking: extrai tabelas do Power BI, consolida as páginas JSON
# e recarrega os destinos Power BI e PostgreSQL na sequência operacional definida.

import requests
import msal
import json
import os
import dotenv
import time
import re
from sqlalchemy import create_engine
import pandas as pd

# Localiza entradas e saídas a partir do script, independentemente da pasta atual do terminal.
DIRETORIO_PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRETORIO_EXTRACOES = os.path.join(DIRETORIO_PROJETO, "dados", "extraidos")
DIRETORIO_CONSOLIDADOS = os.path.join(DIRETORIO_PROJETO, "dados", "consolidados")

# Relaciona os nomes locais/de destino aos nomes preservados nos modelos da origem.
TABELAS_ORIGEM = {
    'contratos': 'Base',
    'contratos_cancelados': 'Cancelados',
    'recebimentos_faturas': 'FatRecebidas',
    'faturas': 'Faturas',
    'negociacoes_ganhas': 'NegGanhas',
    'notas_fiscais': 'NF',
}

# Colunas de negócio existentes no modelo, usadas para desempatar a seleção das páginas.
COLUNAS_ORIGEM = {
    'contratos': ['Tipo_Pessoa', 'Valor', 'Situacao', 'DT_Ativacao', 'Base', 'Mes_Base', 'Quant_Contrato', 'Motivo_Tipo', 'UF'],
    'contratos_cancelados': ['Tipo_Pessoa', 'Valor', 'DT_Cancelamento', 'Quant_Contrato', 'Motivo_Tipo', 'UF'],
    'recebimentos_faturas': ['DT_Recebimento', 'Valor_Recebido', 'Tipo_Pessoa', 'Quant_Fatura', 'Status', 'UF'],
    'faturas': ['DT_Vencimento', 'Valor_Fatura', 'Saldo', 'Situacao', 'Tipo_Pessoa', 'Quant_Fatura', 'Status', 'FPD', 'Mes', 'UF'],
    'negociacoes_ganhas': ['Vlr_Servico', 'DT_Status_Date', 'Tipo_Pessoa', 'Quant_Negociacao', 'UF'],
    'notas_fiscais': ['DT_Emissao', 'Tipo_Pessoa', 'UF', 'Vlr_Liquido', 'Quant_NF'],
}

# IDs demonstrativos: workspace de origem, workspace de destino e dataset consolidado.
customers_groupId = '11111111-1111-4111-8111-111111111111'
combined_groupId = '22222222-2222-4222-8222-222222222222'
combined_dataset = '33333333-3333-4333-8333-333333333333'

dotenv.load_dotenv(os.path.join(DIRETORIO_PROJETO, "configuracoes", ".env"))

banco = "benchmark"
porta = "5432"
username_bd = os.getenv('user_bd')
password_bd = os.getenv('pass_bd')
localhost = os.getenv('localh')

engine = create_engine(f"postgresql://{username_bd}:{password_bd}@{localhost}:{porta}/{banco}")

print()
print("EXECUTANDO API PARA O BENCHMARKING ")
print()

start_time_total = time.time()

# Obtém um token próprio para o pipeline; uma falha de autenticação interrompe o processamento.
def obter_token_msal():

    dotenv.load_dotenv(os.path.join(DIRETORIO_PROJETO, "configuracoes", ".env"))

    tenant_id = os.getenv('tenant')
    client_id = os.getenv('client')
    client_secret = os.getenv('secret')
    username = os.getenv('user')
    password = os.getenv('pass')

    if not tenant_id or not client_id or not client_secret or not username or not password:
        print("Verifique as variáveis de ambiente. Algumas estão ausentes.")
        raise RuntimeError("Autenticação não concluída; processamento interrompido.")

    scopes = ['https://analysis.windows.net/powerbi/api/.default']

    auth_url = f'https://login.microsoftonline.com/{tenant_id}'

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
        return result["access_token"]
    else:
        print("Erro ao obter o token:", result.get("error_description"))
        print("Código do erro:", result.get("error"))
        print("Detalhes do erro:", result)
        raise RuntimeError("Autenticação não concluída; processamento interrompido.")

# Monta a página DAX com desempate pelas colunas existentes, mantendo os campos técnicos RowNumber e ID_business.
def montar_consulta_paginada(tabela_origem, dataset_id, inicio, fim):

    colunas = [column] + [nome for nome in COLUNAS_ORIGEM[table] if nome != column]
    ordenacao = ', '.join(f'{tabela_origem}[{nome}], ASC' for nome in colunas)
    return (
        f'EVALUATE VAR TabelaComRowNumber = ADDCOLUMNS( {tabela_origem}, '
        f'"{tabela_origem}[RowNumber]", RANKX({tabela_origem}, {tabela_origem}[{column}], , ASC), '
        f'"{tabela_origem}[ID_business]", "{dataset_id}") '
        f'VAR AteFim = TOPN({fim}, TabelaComRowNumber, {ordenacao}) '
        f'VAR AntesInicio = TOPN({inicio - 1}, TabelaComRowNumber, {ordenacao}) '
        f'RETURN EXCEPT(AteFim, AntesInicio)'
    )

# Confere a estrutura, a quantidade esperada e registros repetidos entre páginas do mesmo dataset.
def validar_pagina(result, esperadas, identificadores_vistos):
    if 'error' in result or len(result.get('results', [])) != 1:
        raise RuntimeError('Resposta inválida da API; extração interrompida.')
    resultado = result['results'][0]
    if 'error' in resultado or len(resultado.get('tables', [])) != 1:
        raise RuntimeError('Resposta incompleta da API; extração interrompida.')
    linhas = resultado['tables'][0].get('rows', [])
    if len(linhas) != esperadas:
        raise RuntimeError('Quantidade inesperada na página. Verifique empates, limites da API ou alterações na origem.')
    for linha in linhas:
        # A representação estável permite detectar o mesmo registro mesmo com outra ordem de chaves.
        chave = json.dumps(linha, sort_keys=True, ensure_ascii=False)
        if chave in identificadores_vistos:
            raise RuntimeError('Registros indistinguíveis ou repetidos. É necessária uma chave única na origem para paginar com segurança.')
        identificadores_vistos.add(chave)
    return len(linhas)

# Extrai a tabela corrente de cada dataset e retorna somente os caminhos produzidos nesta rodada.
def consultar_tabela():

    tabela_origem = TABELAS_ORIGEM[table]
    # A lista delimita a rodada atual; arquivos antigos no disco não entram na consolidação.
    arquivos_atuais = []

    access_token = obter_token_msal()
    if not access_token:
        raise RuntimeError("Token não obtido; processamento interrompido.")

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }

    url = f'https://api.powerbi.com/v1.0/myorg/groups/{customers_groupId}/datasets'

    response = requests.get(url, headers=headers, timeout=60)

    if response.status_code == 200:
        data1 = response.json()
    else:
        print(f"Erro: {response.status_code} - {response.text}")
        raise RuntimeError("Etapa não concluída; processamento interrompido.")

    dataset_id_ignorado = combined_dataset

    datasets_origem = [d for d in data1.get("value", []) if d["id"] != dataset_id_ignorado]
    if not datasets_origem:
        raise RuntimeError("Nenhum dataset de origem encontrado; carga interrompida.")

    for dataset in data1.get("value", []):

        dataset_id = f"{dataset['id']}"
        identificadores_vistos = set()
        extraidas = 0

        if dataset_id == dataset_id_ignorado:
            print(f"Ignorando conjunto Benchmarking: {dataset_id}")
            continue

        url = f'https://api.powerbi.com/v1.0/myorg/groups/{customers_groupId}/datasets/{dataset_id}/executeQueries'

        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {access_token}'
        }

        body = {
            'queries': [{'query': f'EVALUATE SUMMARIZE({tabela_origem}, "row_count", COUNTROWS({tabela_origem}))'}],
            'serializerSettings': {'includeNulls': True}
        }

        response = requests.post(url, headers=headers, data=json.dumps(body), timeout=60)

        if response.status_code == 200:
            data2 = response.json()
        else:
            print(f"Erro: {response.status_code} - {response.text}")
            raise RuntimeError("Etapa não concluída; processamento interrompido.")

        valor_inicial = int(data2["results"][0]["tables"]
                            [0]["rows"][0]["[row_count]"])

        paginacao = 20000
        quociente, resto = divmod(valor_inicial, paginacao)
        unidades = quociente
        restante = resto

        acumulado_A = 1
        acumulado_B = paginacao

        for i in range(unidades):
            x = acumulado_A
            y = acumulado_B
            unidade = {
                "de": x,
                "para": y,
            }

            url = f'https://api.powerbi.com/v1.0/myorg/groups/{customers_groupId}/datasets/{dataset_id}/executeQueries'

            headers = {
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {access_token}'
            }

            body = {
                'queries': [{'query': montar_consulta_paginada(tabela_origem, dataset_id, x, y)}],
                'serializerSettings': {'includeNulls': True}
            }

            response = requests.post(
                url, headers=headers, data=json.dumps(body), timeout=60)

            if response.status_code == 200:
                result = response.json()
                extraidas += validar_pagina(result, y - x + 1, identificadores_vistos)

                current_dir = DIRETORIO_EXTRACOES
                data_dir = os.path.join(current_dir, table)

                os.makedirs(data_dir, exist_ok=True)

                file_path = os.path.join(
                    data_dir, f'{dataset_id}_pg{i+1}.json')

                with open(file_path, 'w', encoding='utf-8') as file:
                    json.dump(result, file, ensure_ascii=False, indent=4)

                arquivos_atuais.append(file_path)
                print(f'Resultado salvo em: {file_path} com: {unidade}')
            else:
                print(f'Erro: {response.status_code}')
                print(response.json())
                raise RuntimeError("Falha na extração da página; carga interrompida.")

            acumulado_A += paginacao
            acumulado_B += paginacao

        if restante > 0:
            x = acumulado_A
            y = valor_inicial
            unidade = {
                "de": x,
                "para": y,
            }

            url = f'https://api.powerbi.com/v1.0/myorg/groups/{customers_groupId}/datasets/{dataset_id}/executeQueries'

            headers = {
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {access_token}'
            }

            body = {
                'queries': [{'query': montar_consulta_paginada(tabela_origem, dataset_id, x, y)}],
                'serializerSettings': {'includeNulls': True}
            }

            response = requests.post(
                url, headers=headers, data=json.dumps(body), timeout=60)

            if response.status_code == 200:
                result = response.json()
                extraidas += validar_pagina(result, y - x + 1, identificadores_vistos)

                current_dir = DIRETORIO_EXTRACOES
                data_dir = os.path.join(current_dir, table)

                os.makedirs(data_dir, exist_ok=True)

                file_path = os.path.join(
                    data_dir, f'{dataset_id}_pg{unidades+1}.json')

                with open(file_path, 'w', encoding='utf-8') as file:
                    json.dump(result, file, ensure_ascii=False, indent=4)

                arquivos_atuais.append(file_path)
                print(f'Resultado salvo em: {file_path} com: {unidade}')
            else:
                print(f'Erro: {response.status_code}')
                print(response.json())
                raise RuntimeError("Falha na extração da página; carga interrompida.")

        if extraidas != valor_inicial:
            raise RuntimeError("Contagem extraída difere da origem; carga interrompida.")

    if not arquivos_atuais:
        raise RuntimeError("Nenhum registro extraído; carga interrompida para preservar os destinos.")
    return arquivos_atuais

# Reúne as páginas informadas, remove os prefixos das colunas e grava o JSON consolidado da tabela.
def combinar_tabela(arquivos_atuais):

    diretorio_script = DIRETORIO_PROJETO
    pasta_origem = os.path.join(DIRETORIO_EXTRACOES, table)
    pasta_destino = DIRETORIO_CONSOLIDADOS

    try:
        os.makedirs(pasta_destino, exist_ok=True)
    except PermissionError:
        print(f"Erro: Permissão negada para criar a pasta '{pasta_destino}'. Verifique as permissões ou o local.")
        raise RuntimeError("Etapa não concluída; processamento interrompido.")

    if not os.path.exists(pasta_origem):
        print(f"Erro: A pasta de origem '{pasta_origem}' não existe.")
        raise RuntimeError("Etapa não concluída; processamento interrompido.")

    todas_as_linhas = []

    for caminho_atual in arquivos_atuais:
        nome_arquivo = os.path.basename(caminho_atual)
        if os.path.dirname(os.path.abspath(caminho_atual)) != os.path.abspath(pasta_origem):
            raise RuntimeError("Arquivo de extração fora da pasta da tabela.")
        if nome_arquivo.endswith('.json'):
            caminho_arquivo = os.path.join(pasta_origem, nome_arquivo)

            try:

                with open(caminho_arquivo, 'r', encoding='utf-8') as arquivo:
                    dados = json.load(arquivo)

                    if (
                        'error' in dados
                        or not isinstance(dados.get('results'), list)
                        or len(dados['results']) != 1
                        or 'error' in dados['results'][0]
                        or len(dados['results'][0].get('tables', [])) != 1
                        or not isinstance(dados['results'][0]['tables'][0].get('rows'), list)
                    ):
                        raise ValueError("Estrutura JSON de extração inválida.")

                    if "results" in dados and isinstance(dados["results"], list):
                        for resultado in dados["results"]:
                            if "tables" in resultado and isinstance(resultado["tables"], list):
                                for tabela in resultado["tables"]:
                                    if "rows" in tabela and isinstance(tabela["rows"], list):
                                        for linha in tabela["rows"]:

                                            nova_linha = {
                                                re.sub(r'^\w+\[(.+)\]$', r'\1', chave): valor for chave, valor in linha.items()}
                                            todas_as_linhas.append(nova_linha)

            except json.JSONDecodeError as e:
                print(f"Erro ao decodificar o arquivo {nome_arquivo}: {e}")
                raise
            except Exception as e:
                print(f"Erro ao processar o arquivo {nome_arquivo}: {e}")
                raise

    json_combinado = {
        "results": [
            {
                "tables": [
                    {
                        "rows": todas_as_linhas
                    }
                ]
            }
        ]
    }

    caminho_arquivo_combinado = os.path.join(pasta_destino, f'{table}.json')

    with open(caminho_arquivo_combinado, 'w', encoding='utf-8') as arquivo_combinado:
        json.dump(json_combinado, arquivo_combinado, ensure_ascii=False, indent=4)

    print(f"Arquivos JSON combinados e salvos em {caminho_arquivo_combinado}")
    return True

# Remove as linhas do destino Power BI para a recarga completa; falhas impedem o envio seguinte.
def deletar_tabela():

    access_token = obter_token_msal()
    if not access_token:
        raise RuntimeError("Token não obtido; processamento interrompido.")

    url = f'https://api.powerbi.com/v1.0/myorg/groups/{combined_groupId}/datasets/{combined_dataset}/tables/{table}/rows'

    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {access_token}'
    }

    response = requests.delete(url, headers=headers, timeout=60)

    if response.status_code == 200:
        print('Linhas excluídas com sucesso.')
        return True
    else:
        print(f'Erro ao excluir linhas: {response.status_code} - {response.text}')
        raise RuntimeError('Exclusão no destino não concluída; recarga interrompida.')

# Envia o consolidado ao Power BI em lotes de até 10.000 linhas, com tempo limite de requisição.
def carregar_tabela():

    access_token = obter_token_msal()
    if not access_token:
        raise RuntimeError("Token não obtido; processamento interrompido.")

    file_path = os.path.join(DIRETORIO_CONSOLIDADOS, f'{table}.json')

    with open(file_path, 'r', encoding='utf-8') as file:
        data = json.load(file)

    all_rows = data["results"][0]["tables"][0]["rows"]

    url = f'https://api.powerbi.com/v1.0/myorg/groups/{combined_groupId}/datasets/{combined_dataset}/tables/{table}/rows'

    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {access_token}'
    }

    batch_size = 10000
    total_rows = len(all_rows)

    print(f"Total de linhas a serem enviadas: {total_rows}")

    for i in range(0, total_rows, batch_size):
        batch = all_rows[i:i+batch_size]
        data_to_send = {"rows": batch}

        response = requests.post(url, headers=headers, data=json.dumps(data_to_send), timeout=60)

        if response.status_code == 200:
            print(f'Lote {i//batch_size + 1} enviado com sucesso.')
        else:
            print(f'Erro ao adicionar lote {i//batch_size + 1}: {response.status_code} - {response.text}')
            raise RuntimeError("Carga no Power BI incompleta; processamento interrompido.")

    return True

# Converte o consolidado em DataFrame e substitui a tabela correspondente no PostgreSQL.
def carregar_banco():

    file_path = os.path.join(DIRETORIO_CONSOLIDADOS, f'{table}.json')

    with open(file_path, 'r', encoding='utf-8') as file:
        data = json.load(file)

    all_rows = data["results"][0]["tables"][0]["rows"]

    df = pd.DataFrame(all_rows)

    df.to_sql(table, con=engine, if_exists='replace', index=False)
    return True

# Coordena as cinco etapas da tabela corrente e informa sucesso somente após todas concluírem.
def executar_funcoes():

    print(120*"-")
    print()

    print(f"Carregando tabela '{table}'...")
    print()

    arquivos_atuais = consultar_tabela()
    if not arquivos_atuais or not combinar_tabela(arquivos_atuais):
        raise RuntimeError('Extração ou consolidação não concluída; carga interrompida.')
    if not deletar_tabela():
        raise RuntimeError('Exclusão no Power BI não concluída.')
    if not carregar_tabela():
        raise RuntimeError('Carga no Power BI não concluída.')
    if not carregar_banco():
        raise RuntimeError('Carga no PostgreSQL não concluída.')

    print(f"Tabela '{table}' carregada com sucesso!")
    print()

# Mantém a ordem de processamento das seis tabelas.
table = 'faturas'
column = 'DT_Vencimento'
executar_funcoes()

table = 'contratos'
column = 'DT_Ativacao'
executar_funcoes()

table = 'contratos_cancelados'
column = 'DT_Cancelamento'
executar_funcoes()

table = 'recebimentos_faturas'
column = 'DT_Recebimento'
executar_funcoes()

table = 'negociacoes_ganhas'
column = 'DT_Status_Date'
executar_funcoes()

table = 'notas_fiscais'
column = 'DT_Emissao'
executar_funcoes()

end_time_total = time.time()

exec_time_total = (end_time_total - start_time_total) / 60

print(f"\nTempo total de execução do script: {exec_time_total:.2f} minutos")
print()

# Cria um dataset Push no Power BI com o esquema das seis tabelas de benchmarking.
# Esta etapa usa o token salvo e deve ser executada somente quando o destino precisar ser criado.

import requests
import json
import os

# Localiza entradas e saídas a partir do script, independentemente da pasta atual do terminal.
DIRETORIO_PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRETORIO_METADADOS = os.path.join(DIRETORIO_PROJETO, "dados", "autenticacao_e_metadados")

group_id = '22222222-2222-4222-8222-222222222222'

# Envia nomes, campos e tipos das tabelas para criar o destino; imprime a resposta com o novo ID.
def criar_conjunto():

    caminho_arquivo = os.path.join(DIRETORIO_METADADOS, "token_acesso.json")

    with open(caminho_arquivo, 'r', encoding='utf-8') as arquivo:
        dados = json.load(arquivo)
        access_token = dados.get("access_token")

    url = f'https://api.powerbi.com/v1.0/myorg/groups/{group_id}/datasets'

    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {access_token}'
    }

    # Esquema do dataset Push: cada tabela declara suas colunas, tipos e formatos.
    body = {
            "name": "Benchmarking Demonstrativo",
            "defaultMode": "Push",
            "tables": [
                {

                    "name": "contratos",
                    "columns": [
                        { "name": "Tipo_Pessoa", "dataType": "string" },
                        { "name": "Valor", "dataType": "Double", "formatString": "Currency" },
                        { "name": "Situacao", "dataType": "string" },
                        { "name": "DT_Ativacao", "dataType": "DateTime", "formatString": "dd/mm/yyyy" },
                        { "name": "Base", "dataType": "string" },
                        { "name": "Mes_Base", "dataType": "Int64" },
                        { "name": "Quant_Contrato", "dataType": "Int64" },
                        { "name": "Motivo_Tipo", "dataType": "string" },
                        { "name": "UF", "dataType": "string" },
                        { "name": "RowNumber", "dataType": "Int64" },
                        { "name": "ID_business", "dataType": "string" }
                    ]
                },
                {

                    "name": "contratos_cancelados",
                    "columns": [
                        { "name": "Tipo_Pessoa", "dataType": "string" },
                        { "name": "Valor", "dataType": "Double", "formatString": "Currency" },
                        { "name": "DT_Cancelamento", "dataType": "DateTime", "formatString": "dd/mm/yyyy" },
                        { "name": "Quant_Contrato", "dataType": "Int64" },
                        { "name": "Motivo_Tipo", "dataType": "string" },
                        { "name": "UF", "dataType": "string" },
                        { "name": "RowNumber", "dataType": "Int64" },
                        { "name": "ID_business", "dataType": "string" }
                    ]
                },
                {

                    "name": "recebimentos_faturas",
                    "columns": [
                        { "name": "DT_Recebimento", "dataType": "DateTime", "formatString": "dd/mm/yyyy" },
                        { "name": "Valor_Recebido", "dataType": "Double", "formatString": "Currency" },
                        { "name": "Tipo_Pessoa", "dataType": "string" },
                        { "name": "Quant_Fatura", "dataType": "Int64" },
                        { "name": "Status", "dataType": "string" },
                        { "name": "UF", "dataType": "string" },
                        { "name": "RowNumber", "dataType": "Int64" },
                        { "name": "ID_business", "dataType": "string" }
                    ]
                },
                {

                    "name": "faturas",
                    "columns": [
                        { "name": "DT_Vencimento", "dataType": "DateTime", "formatString": "dd/mm/yyyy" },
                        { "name": "Valor_Fatura", "dataType": "Double", "formatString": "Currency" },
                        { "name": "Saldo", "dataType": "Double", "formatString": "Currency" },
                        { "name": "Situacao", "dataType": "string" },
                        { "name": "Tipo_Pessoa", "dataType": "string" },
                        { "name": "Quant_Fatura", "dataType": "Int64" },
                        { "name": "Status", "dataType": "string" },
                        { "name": "FPD", "dataType": "string" },
                        { "name": "Mes", "dataType": "Int64" },
                        { "name": "UF", "dataType": "string" },
                        { "name": "RowNumber", "dataType": "Int64" },
                        { "name": "ID_business", "dataType": "string" }
                    ]
                },
                {

                    "name": "negociacoes_ganhas",
                    "columns": [
                        { "name": "Vlr_Servico", "dataType": "Double", "formatString": "Currency" },
                        { "name": "DT_Status_Date", "dataType": "DateTime", "formatString": "dd/mm/yyyy" },
                        { "name": "Tipo_Pessoa", "dataType": "string" },
                        { "name": "Quant_Negociacao", "dataType": "Int64" },
                        { "name": "UF", "dataType": "string" },
                        { "name": "RowNumber", "dataType": "Int64" },
                        { "name": "ID_business", "dataType": "string" }
                    ]
                },
                {

                    "name": "notas_fiscais",
                    "columns": [
                        { "name": "DT_Emissao", "dataType": "DateTime", "formatString": "dd/mm/yyyy" },
                        { "name": "Tipo_Pessoa", "dataType": "string" },
                        { "name": "UF", "dataType": "string" },
                        { "name": "Vlr_Liquido", "dataType": "Double", "formatString": "Currency" },
                        { "name": "Quant_NF", "dataType": "Int64" },
                        { "name": "RowNumber", "dataType": "Int64" },
                        { "name": "ID_business", "dataType": "string" }
                    ]
                }
            ]
        }

    response = requests.post(url, headers=headers, data=json.dumps(body), timeout=60)

    if response.status_code == 201:
        print("Dataset criado com sucesso!")
        print("Resposta:", response.json())
    else:
        print("Erro ao criar o dataset:", response.status_code, response.text)

criar_conjunto()

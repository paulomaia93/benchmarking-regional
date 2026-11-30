# Benchmarking Regional — Integração de Dados

Pipeline em Python para reunir indicadores de diferentes clientes, consolidar uma base comum e apoiar comparações de desempenho por região. A solução consulta modelos do Power BI Service por API REST e DAX, organiza as respostas em JSON e atualiza um dataset Power BI e uma base PostgreSQL.

O problema tratado é a dispersão das informações entre vários modelos de dados. Ao padronizar a extração e reunir as origens em tabelas comuns, o projeto fornece uma base atualizável para análises de benchmarking e para uma iniciativa com potencial de evoluir como produto.

**Esta cópia usa dados fictícios.** Credenciais, IDs, token, registros e exemplos de execução são demonstrativos. Os scripts mantêm as operações de integração: as amostras permitem examinar o resultado, mas não substituem a API nem permitem autenticação.

## 1. Arquitetura e fluxo de dados

```mermaid
flowchart TB
    config["configuracoes/.env"]

    subgraph auxiliares["Preparação e consulta auxiliar — execução separada"]
        direction TB
        token_script["get_token.py"] --> entra_aux["Microsoft Entra ID<br/>MSAL"]
        entra_aux --> token_json[("token_acesso.json")]
        token_json --> grupos_script["get_groups.py"] --> workspaces_json[("workspaces_powerbi.json")]
        token_json --> datasets_script["get_datasets.py"] --> datasets_json[("datasets_powerbi.json")]
        token_json --> push_script["push_dataset.py"] --> destino["Cria dataset de destino<br/>no Power BI"]
    end

    subgraph principal["Processamento principal — main.py"]
        direction TB
        main["Autentica diretamente<br/>via MSAL"] --> api["API REST do Power BI<br/>consultas DAX"]
        api --> extracao["Extração paginada<br/>e validação"]
        extracao --> arquivos["JSONs extraídos<br/>por tabela, origem e página"]
        arquivos --> consolidacao["Consolidação por tabela<br/>6 JSONs"]
        consolidacao --> recarga["Power BI<br/>limpa e recarrega as tabelas"]
        consolidacao --> dataframe["pandas<br/>DataFrame em memória"]
        dataframe --> postgres[("PostgreSQL<br/>tabelas atualizadas")]
    end

    config --> token_script
    config --> main
```

Os scripts auxiliares consultam metadados ou criam o dataset de destino; eles não fazem parte da execução de `main.py`. No fluxo principal, o JSON consolidado é lido pelo pandas e convertido em um `DataFrame` **em memória**. Os dados seguem para a tabela correspondente no PostgreSQL, substituindo os registros anteriores, sem gerar um arquivo intermediário para essa carga.

O processamento principal percorre seis tabelas. Para cada uma:

1. Obtém um token e lista os datasets do workspace de origem, ignorando o dataset consolidado caso ele apareça nessa lista.
2. Consulta a contagem de registros com DAX e divide a extração em páginas de até 20.000 linhas.
3. Monta as páginas com `RANKX`, `TOPN` e `EXCEPT`, usando os campos existentes para desempatar a ordenação. Mantém `RowNumber` e acrescenta `ID_business` para identificar o dataset de origem.
4. Confere a quantidade de cada página, detecta registros repetidos e grava a resposta JSON na pasta da tabela.
5. Consolida somente os arquivos produzidos na rodada atual e remove os prefixos dos nomes das colunas. Por exemplo, `Faturas[Valor_Fatura]` passa a ser `Valor_Fatura`.
6. Exclui as linhas anteriores da tabela no Power BI e envia o consolidado em lotes de até 10.000 linhas.
7. Grava os mesmos dados na tabela correspondente do PostgreSQL, substituindo os registros anteriores.

As etapas precisam concluir para a mensagem de sucesso da tabela ser emitida. Uma falha interrompe o processamento; operações externas já concluídas não são revertidas automaticamente.

## 2. Organização dos diretórios

```text
01-Benchmarking-Regional/
├── README.md
├── .gitignore
├── .dockerignore
├── configuracoes/
│   ├── .env
│   └── requirements.txt
├── infraestrutura/
│   ├── docker-compose.yaml
│   └── dockerfile
├── scripts/
│   ├── get_token.py
│   ├── get_groups.py
│   ├── get_datasets.py
│   ├── push_dataset.py
│   └── main.py
├── dados/
│   ├── autenticacao_e_metadados/
│   │   ├── token_acesso.json
│   │   ├── workspaces_powerbi.json
│   │   └── datasets_powerbi.json
│   ├── extraidos/
│   │   ├── contratos/
│   │   ├── contratos_cancelados/
│   │   ├── recebimentos_faturas/
│   │   ├── faturas/
│   │   ├── negociacoes_ganhas/
│   │   └── notas_fiscais/
│   └── consolidados/
│       ├── contratos.json
│       ├── contratos_cancelados.json
│       ├── recebimentos_faturas.json
│       ├── faturas.json
│       ├── negociacoes_ganhas.json
│       └── notas_fiscais.json
└── logs/
    ├── app.log              # Criado na execução dos scripts auxiliares
    └── exemplos/            # Logs e capturas de terminal fictícios
```

| Componente | Finalidade |
| --- | --- |
| `configuracoes/.env` | Parâmetros de autenticação Microsoft e conexão PostgreSQL. Contém valores fictícios nesta cópia. |
| `configuracoes/requirements.txt` | Dependências diretas e transitivas com versões fixadas. |
| `infraestrutura/dockerfile` | Define a imagem Python, instala dependências e inicia `scripts/main.py`. |
| `infraestrutura/docker-compose.yaml` | Define o serviço, a rede e as montagens de configuração, dados e logs. |
| `scripts/` | Código de autenticação, descoberta de recursos, criação do destino e processamento. |
| `dados/autenticacao_e_metadados/` | Token e inventários de workspaces e datasets. São saídas auxiliares, não dados de negócio consolidados. |
| `dados/extraidos/` | Respostas da API separadas por tabela, dataset de origem e página. |
| `dados/consolidados/` | Um JSON por tabela, reunindo os registros das origens da rodada. |
| `logs/` | Log operacional dos scripts auxiliares e exemplos identificados de execução. |
| `.gitignore` | Padrões de exclusão documentados e comentados nesta versão demonstrativa. |
| `.dockerignore` | Exclusões ativas para impedir que configuração local, dados, logs e caches sejam incorporados à imagem. |

## 3. Tabelas e resultados gerados

| Origem no Power BI | Nome local e de destino | Informações reunidas | Data de referência |
| --- | --- | --- | --- |
| `Faturas` | `faturas` | Faturas, vencimentos, valores, saldos e situação | `DT_Vencimento` |
| `Base` | `contratos` | Base de contratos, ativação e situação | `DT_Ativacao` |
| `Cancelados` | `contratos_cancelados` | Cancelamentos, valores, motivos e quantidades | `DT_Cancelamento` |
| `FatRecebidas` | `recebimentos_faturas` | Valores recebidos, datas, quantidades e status | `DT_Recebimento` |
| `NegGanhas` | `negociacoes_ganhas` | Negociações comerciais ganhas e valores de serviços | `DT_Status_Date` |
| `NF` | `notas_fiscais` | Emissão, valores líquidos e quantidade de notas fiscais | `DT_Emissao` |

`TABELAS_ORIGEM`, em `main.py`, relaciona os nomes locais aos nomes dos modelos consultados. `COLUNAS_ORIGEM` define os campos usados no desempate das páginas. O esquema completo de nomes, tipos e formatos do destino está em `push_dataset.py`. As consultas preservam os nomes da origem; as pastas e as cargas usam os nomes locais. Campos como `Base` e `Mes_Base` continuam com seus nomes de origem.

**Extração:** os arquivos seguem o padrão `<ID_DO_DATASET>_pg<N>.json`. A estrutura da resposta é `results → tables → rows`; `ID_business` corresponde ao ID no nome do arquivo. O mesmo dataset é identificado de forma consistente nas seis tabelas.

**Consolidação:** cada arquivo em `dados/consolidados/` mantém a hierarquia JSON e reúne as origens de uma tabela. Os campos deixam de ter o prefixo da tabela. Esses consolidados são a entrada para as cargas Power BI e PostgreSQL.

As amostras contêm **11 origens por tabela**, com **12 registros por arquivo de extração** e **132 por consolidado**. São 66 arquivos de extração, seis consolidados e três arquivos auxiliares: **75 JSONs**. Há valores inteiros, decimais, datas em texto e campos nulos para representar os formatos recebidos. As tabelas compartilham a identificação da origem, mas o código não estabelece relacionamentos adicionais entre elas nem constrói um painel de BI.

## 4. Scripts, funções e dependências entre componentes

| Script | Responsabilidade e dependências |
| --- | --- |
| `get_token.py` | Lê o `.env`, autentica com MSAL e salva `token_acesso.json` para os três scripts auxiliares seguintes. |
| `get_groups.py` | Lê o token salvo, lista workspaces e grava `workspaces_powerbi.json`. Serve à identificação dos recursos acessíveis. |
| `get_datasets.py` | Lê o token salvo e lista datasets do workspace configurado em `id_grupo`. Grava `datasets_powerbi.json`, que contém metadados dos modelos. |
| `push_dataset.py` | Lê o token salvo e cria o dataset Push `Benchmarking Demonstrativo`, declarando as seis tabelas e suas colunas. Imprime a resposta da criação. |
| `main.py` | Obtém seu próprio token, extrai as seis tabelas, valida as páginas, consolida os arquivos e recarrega os destinos. Não depende do arquivo de token nem lê os inventários dos scripts auxiliares. |

Os três scripts `get_*.py` compartilham duas funções de conectividade:

| Função | Comportamento |
| --- | --- |
| `verificar_conexao_net(timeout=5)` | Testa uma conexão TCP ao DNS público na porta 53. É uma verificação de conectividade, não de autenticação ou disponibilidade da API. |
| `aguardar_conexao_net()` | Repete a verificação a cada 25 segundos e registra avisos enquanto a conexão não está disponível. |

As funções específicas dos auxiliares são `obter_token_msal()` em `get_token.py`, `consulta_grupos()` em `get_groups.py`, `consulta_conjuntos()` em `get_datasets.py` e `criar_conjunto()` em `push_dataset.py`. Elas executam as responsabilidades da tabela acima. A versão de `obter_token_msal()` em `get_token.py` registra falhas e retorna `None`; a versão em `main.py` interrompe o pipeline com uma exceção.

Funções do processamento principal:

| Função | Entrada ou contexto | Resultado |
| --- | --- | --- |
| `obter_token_msal()` | Configuração Microsoft no `.env` | Token em memória; interrompe a execução quando a autenticação falha. |
| `montar_consulta_paginada(tabela_origem, dataset_id, inicio, fim)` | Tabela e coluna correntes, campos de desempate e limites | Consulta DAX da página. |
| `validar_pagina(result, esperadas, identificadores_vistos)` | Resposta da API, quantidade esperada e registros já vistos na origem | Quantidade validada; rejeita estrutura incompleta, divergência e repetição. |
| `consultar_tabela()` | `table`, `column` e workspaces configurados | Lista dos caminhos das páginas geradas nesta rodada. |
| `combinar_tabela(arquivos_atuais)` | Lista retornada pela extração | JSON consolidado da tabela; sinaliza conclusão. |
| `deletar_tabela()` | Dataset de destino e tabela corrente | Exclusão das linhas anteriores ou interrupção em caso de falha. |
| `carregar_tabela()` | JSON consolidado | Envio em lotes ao Power BI ou interrupção em caso de falha. |
| `carregar_banco()` | JSON consolidado e conexão SQLAlchemy | Substituição da tabela PostgreSQL. |
| `executar_funcoes()` | Tabela e coluna correntes | Executa extração, consolidação, exclusão, carga Power BI e carga PostgreSQL; informa sucesso ao concluir. |

## 5. Tecnologias e decisões técnicas

| Tecnologia ou recurso | Uso no projeto |
| --- | --- |
| Python e `requests` | Coordenação do fluxo e requisições HTTP à API REST do Power BI. |
| Microsoft Entra ID e `msal` | Autenticação com aplicação confidencial e usuário/senha, conforme o fluxo implementado. |
| DAX | Contagem, classificação e seleção dos registros em páginas. |
| JSON | Preservação das respostas intermediárias e armazenamento dos consolidados. |
| `pandas` | Conversão dos registros consolidados em DataFrame para persistência. |
| SQLAlchemy, `psycopg2-binary` e PostgreSQL | Conexão e gravação das tabelas de destino. |
| `python-dotenv` | Leitura da configuração local. |
| `logging` e saídas de terminal | Acompanhamento das consultas auxiliares e do processamento principal. |
| Docker e Docker Compose | Ambiente de execução, configuração de rede e persistência dos arquivos no host. |

A extração é paginada para limitar o volume de cada resposta. A lista de arquivos da rodada impede que páginas antigas sejam misturadas à consolidação. Os caminhos são calculados a partir de `__file__`, permitindo localizar os arquivos independentemente da pasta atual do terminal. A carga é completa: o projeto não implementa atualização incremental nem uma transação conjunta entre Power BI e PostgreSQL.

## 6. Configuração e execução

### Requisitos

- Python com suporte às versões de `configuracoes/requirements.txt`, ou Docker Compose para executar a imagem baseada em Python 3.13.
- Aplicação Microsoft registrada, usuário e permissões compatíveis com o fluxo MSAL e com as operações necessárias no Power BI.
- Modelos de origem com as seis tabelas e os campos esperados, dataset Push de destino compatível e PostgreSQL acessível.

As credenciais e os IDs fornecidos são fictícios. **Os scripts realizam integrações reais quando configurados; não há um modo de simulação integrado.** As chamadas finais dos arquivos também são executadas ao importá-los, pois não há proteção por `if __name__ == '__main__'`.

### Configuração local

Antes de criar ambiente virtual, preencher credenciais ou gerar dados reais, ative as exclusões documentadas no `.gitignore` e trabalhe em uma cópia separada da versão pública.

| Variável no `.env` | Finalidade |
| --- | --- |
| `tenant` | ID do tenant Microsoft Entra ID. |
| `client` | ID da aplicação registrada. |
| `secret` | Segredo da aplicação. |
| `user`, `pass` | Usuário e senha utilizados na autenticação MSAL. |
| `user_bd`, `pass_bd` | Usuário e senha PostgreSQL. |
| `localh` | Host PostgreSQL acessível ao processo. |

O código usa o banco PostgreSQL `benchmark`, na porta `5432`. Os workspaces e o dataset são definidos nos scripts:

- Em `main.py`: `customers_groupId` é a origem; `combined_groupId` e `combined_dataset` identificam o destino.
- Em `get_datasets.py`: `id_grupo` determina o workspace cujos datasets serão listados.
- Em `push_dataset.py`: `group_id` determina o workspace onde o destino será criado.

Mantenha as referências de destino coerentes. Ao criar um dataset real, use o ID retornado pela API em `combined_dataset` antes de executar o pipeline. Os inventários auxiliares não atualizam esses parâmetros automaticamente. O `push_dataset.py` cria um novo destino; não migra ou renomeia tabelas de um dataset existente.

### Instalação no Windows — CMD

A partir da raiz do projeto:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r configuracoes/requirements.txt
```

As dependências diretas e transitivas estão fixadas no arquivo de requisitos. Em outros sistemas, use o procedimento equivalente para ativar o ambiente virtual.

### Consultar recursos, preparar o destino e processar

```bat
python scripts/get_token.py
python scripts/get_groups.py
python scripts/get_datasets.py
```

As duas consultas auxiliam a identificação de workspaces e datasets. O token deve existir e estar válido para elas e para a criação do destino.

Execute a criação **somente se for necessário criar o dataset**:

```bat
python scripts/push_dataset.py
```

Após conferir a configuração e o ID do destino, execute o fluxo principal:

```bat
python scripts/main.py
```

O pipeline processa, nesta ordem: `faturas`, `contratos`, `contratos_cancelados`, `recebimentos_faturas`, `negociacoes_ganhas` e `notas_fiscais`. Ele autentica diretamente, sem exigir a execução prévia dos scripts auxiliares quando o destino já está preparado.

### Execução com Docker

```bat
docker compose -f infraestrutura/docker-compose.yaml up --build
```

O Compose usa a raiz como contexto de build e aponta para `infraestrutura/dockerfile`. Monta `configuracoes/.env` como somente leitura e monta `dados/` e `logs/` para persistência no host. O `.dockerignore` mantém esses conteúdos fora da imagem. O modo de rede `host` depende do ambiente Docker utilizado; o host PostgreSQL precisa ser alcançável a partir do contêiner.

Executar a imagem diretamente exige fornecer montagens equivalentes. O serviço inicia o processamento de uma rodada; não há agendador ou política de execução periódica configurados neste repositório.

## 7. Monitoramento e exemplos de execução

`get_token.py`, `get_groups.py` e `get_datasets.py` usam o logger `app`, nível mínimo **INFO**, com saída para o terminal e para `logs/app.log`. O arquivo é UTF-8 e recebe novas linhas por acréscimo. Não há rotação nem um arquivo diferente por rodada. O formato é:

```text
dd/mm/aaaa HH:MM:SS - NÍVEL - mensagem
```

Os registros podem conter **INFO**, **WARNING** e **ERROR**. A chamada **DEBUG** do erro de autenticação não é registrada com o nível atual. No erro HTTP de `get_groups.py`, a resposta é impressa com `print`; ela não é gravada como ERROR no `app.log`.

`main.py` e `push_dataset.py` usam `print`, sem data e nível automáticos ou arquivo de log próprio. A função de carga PostgreSQL não imprime uma confirmação individual; o coordenador informa o sucesso da tabela ao fim da sequência.

Os **11 arquivos em `logs/exemplos/` são simulações**, não registros de execução em produção. Os caminhos `/app/...` representam a organização no contêiner. As capturas `.txt` documentam a saída de terminal e não são criadas automaticamente pelos scripts.

| Exemplo | O que demonstra |
| --- | --- |
| [sucesso/app.log](logs/exemplos/sucesso/app.log) | Autenticação, consulta de workspaces e consulta de datasets, nessa ordem. |
| [alerta_conexao/app.log](logs/exemplos/alerta_conexao/app.log) | Duas verificações sem conexão, separadas por 25 segundos, seguidas de sucesso. |
| [erro_autenticacao/app.log](logs/exemplos/erro_autenticacao/app.log) | Descrição e código da falha de autenticação como ERROR. |
| [configuracao_ausente/app.log](logs/exemplos/configuracao_ausente/app.log) | Falta de variáveis de autenticação. |
| [erro_datasets/app.log](logs/exemplos/erro_datasets/app.log) | Consulta de datasets rejeitada, com código HTTP e resposta no logger. |
| [erro_grupos/app.log](logs/exemplos/erro_grupos/app.log) | Registro INFO de início da consulta de workspaces. |
| [erro_grupos/terminal.txt](logs/exemplos/erro_grupos/terminal.txt) | Erro HTTP e resposta impressos na consulta de workspaces. |
| [main_sucesso.txt](logs/exemplos/terminal/main_sucesso.txt) | Extração das 11 origens e carga dos 132 registros de cada uma das seis tabelas, com tempo total simulado. |
| [main_erro_consulta.txt](logs/exemplos/terminal/main_erro_consulta.txt) | Trecho de falha da consulta de `faturas`, incluindo a mensagem final da exceção. Não inclui o traceback completo nem uma rodada completa. |
| [push_dataset_sucesso.txt](logs/exemplos/terminal/push_dataset_sucesso.txt) | Criação bem-sucedida do dataset e resposta com o novo ID. |
| [push_dataset_erro.txt](logs/exemplos/terminal/push_dataset_erro.txt) | Criação do dataset rejeitada. |

## 8. Condições de operação e dados demonstrativos

- **Dados ambíguos:** contagens divergentes, páginas incompletas ou registros indistinguíveis interrompem a carga. Se as colunas existentes não distinguirem os registros, é necessária uma chave única na origem. Mudanças na origem durante a extração também exigem controle de atualização ou snapshot.
- **Ausência de páginas:** se a extração não produzir arquivos, a rotina interrompe a carga para preservar os destinos. Arquivos antigos permanecem no disco, mas não entram automaticamente na rodada atual.
- **Recarga e falhas:** o Power BI é esvaziado antes do envio e a tabela PostgreSQL é substituída. Uma falha interrompe as etapas seguintes, mas pode deixar o destino parcialmente atualizado. Não há rollback distribuído.
- **Autenticação e rede:** o fluxo exige configuração e permissões compatíveis. As chamadas HTTP de consulta e carga usam tempos limite; os auxiliares verificam conectividade antes das consultas, mas essa verificação não garante acesso à API.
- **Versionamento:** todas as regras do `.gitignore` estão comentadas nesta versão demonstrativa. Descomente os padrões necessários antes de inserir credenciais ou gerar arquivos reais. Isso não retira arquivos já rastreados do Git. Os scripts podem sobrescrever as amostras; use uma cópia de operação separada e revise todo conteúdo antes de publicar. O `.dockerignore` permanece ativo e tem uma função independente.

As versões de dependências foram instaladas e verificadas localmente em Python 3.12; a resolução de pacotes para Linux/Python 3.13 também foi conferida. Os cenários locais de processamento e falha foram verificados com dados fictícios e banco temporário. Isso não comprova a execução das consultas DAX ou das integrações em Power BI/PostgreSQL reais, nem a execução da imagem Docker no servidor de destino.

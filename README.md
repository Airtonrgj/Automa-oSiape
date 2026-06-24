# Automação SIAPE

Script em Python que automatiza, via navegador (Selenium), o download dos relatórios mensais de status do eSocial no SIAPE (https://siape.sead.pi.gov.br) para um ou mais órgãos, e depois junta todos os arquivos baixados em uma única planilha Excel.

## O que ele faz

Para cada órgão informado, o script:

1. Abre um navegador (Chrome ou Brave) e faz login no SIAPE.
2. Seleciona o órgão pelo nome.
3. Acessa a página de relatório de status do eSocial.
4. Para cada um dos 12 meses do ano configurado, inicia o relatório, baixa o Excel gerado e renomeia o arquivo para `relatorio_<ORGAO>_<MES>_<ANO>.xlsx`.
5. Ao final de todos os órgãos, lê todos os `.xlsx` baixados, garante que cada um tenha uma coluna `Orgao`, e concatena tudo em um único arquivo `ARQUIVO_FINAL_UNIDO_TODOS_<ANO>.xlsx`.

Cada órgão roda em uma thread/navegador próprio e em paralelo (`ThreadPoolExecutor`), até o limite definido em `MAX_PARALELO`.

## Requisitos

- Python 3.10+
- Google Chrome ou Brave Browser instalado
- Acesso de rede ao SIAPE (`siape.sead.pi.gov.br`)

O Selenium 4 já baixa o driver do navegador automaticamente (Selenium Manager), não é necessário instalar o `chromedriver` manualmente.

## Instalação

```bash
git clone https://github.com/Airtonrgj/Automa-oSiape.git
cd Automa-oSiape

python -m venv .venv
source .venv/bin/activate      # Linux/Mac
# .venv\Scripts\activate       # Windows

pip install -r requirements.txt
```

> Em distros como Arch/Ubuntu novos, o `pip` pode recusar instalar fora de um venv (`externally-managed-environment`). Por isso o venv acima é obrigatório — sempre ative com `source .venv/bin/activate` antes de instalar pacotes ou rodar o script.

## Configuração

Antes de rodar, edite as variáveis no topo de `novaautomacao.py`:

| Variável | Descrição |
|---|---|
| `USUARIO` | Login de acesso ao SIAPE |
| `SENHA` | Senha de acesso ao SIAPE |
| `ANO` | Ano dos relatórios a baixar (ex: `"2025"`) |
| `ORGAOS` | Lista com o nome exato de cada órgão, como aparece na busca do SIAPE (ex: `["SEDUC", "SEAD"]`) |
| `MAX_PARALELO` | Quantos navegadores abrir simultaneamente (cada um consome ~300-500MB de RAM; recomendado no máximo 4) |
| `NAVEGADOR` | `"auto"` (detecta Brave, senão usa Chrome), `"brave"` ou `"chrome"` |

**Nunca commite o arquivo com `USUARIO`/`SENHA` preenchidos** — essas credenciais ficam expostas no histórico do Git para sempre, mesmo que o valor seja removido depois.

## Como executar

```bash
source .venv/bin/activate
python novaautomacao.py
```

O progresso de cada órgão é impresso no terminal em tempo real. Ao final, um resumo mostra quantos meses tiveram erro por órgão.

## Saída

Os arquivos baixados e o arquivo final ficam em `downloads/`, na raiz do projeto:

- `relatorio_<ORGAO>_<MES>_<ANO>.xlsx` — um por órgão/mês
- `ARQUIVO_FINAL_UNIDO_TODOS_<ANO>.xlsx` — todos os meses/órgãos consolidados

## Solução de problemas

- **`error: externally-managed-environment` ao instalar pacotes**: o venv não está ativado. Rode `source .venv/bin/activate` antes do `pip install`.
- **Import não resolvido no VS Code (Pylance)**: selecione o interpretador correto via `Ctrl+Shift+P` → "Python: Select Interpreter" → escolha o que está em `.venv/bin/python`.
- **"Nenhum resultado encontrado para '<ORGAO>'"**: o nome em `ORGAOS` precisa ser exatamente igual ao que aparece na busca de empresa do SIAPE.
- **Timeout esperando elemento da página**: o SIAPE pode ter mudado o layout, ou a conexão está lenta — ajuste os `timeout` nas chamadas `WebDriverWait` se necessário.

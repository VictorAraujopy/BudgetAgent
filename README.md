# BudgetAgent

Agente que lê os pedidos de orçamento que chegam por e-mail numa loja de materiais elétricos, entende o que o cliente pediu e monta o orçamento, que é entregue na plataforma selecionada pela loja.

## Como funciona

```
Gmail → filtro → texto limpo → LLM → pedido (JSON) → conferência → busca de preços → orçamento → entrega
```

1. **Coleta:** a cada ciclo, o agente busca no Gmail (IMAP) os e-mails com palavra de orçamento no assunto (`orçamento`, `cotação`, `proposta` e variações), a partir de uma data configurada. O acesso é só de leitura: nada é movido nem marcado como lido. A única mudança que o agente faz é adicionar uma label própria (`BudgetAgent/processado`, `BudgetAgent/ignorado` ou `BudgetAgent/falhou`), que registra o que já foi tratado.
2. **Filtro:** pelo cabeçalho, ficam de fora os e-mails que não podem ser pedido novo: enviados pela própria loja, newsletters, mensagens automáticas, respostas e encaminhamentos.
3. **Texto limpo:** o corpo do e-mail vira markdown, mantendo as tabelas de itens, e o texto de cada anexo PDF vem logo depois. Os links perdem os parâmetros de rastreio, e os e-mails e telefones são mascarados antes de qualquer coisa sair da máquina.
4. **Extração:** um LLM (via OpenRouter) devolve o pedido num JSON validado com Pydantic. O JSON diz se é mesmo um cliente pedindo preço e traz os itens (descrição, quantidade, unidade, link de referência), o CNPJ de faturamento e as observações.
5. **Conferência:** o código confere se cada descrição, link e CNPJ devolvido pelo LLM existe no e-mail original.
6. **Busca de preços** *(em desenvolvimento)*: o estoque no ERP da loja (só leitura) e, quando não houver, o menor preço na internet. Preço nunca passa pelo LLM: quem monta o orçamento é o código.
7. **Entrega** *(em desenvolvimento)*: o orçamento é entregue na plataforma selecionada.

## Situação

| Etapa | Situação |
|---|---|
| Coleta, filtro e labels no Gmail | pronta |
| Texto limpo (corpo + anexos PDF) | pronta |
| Extração com LLM + conferência | pronta |
| Busca de preços | em desenvolvimento |
| Montagem e entrega do orçamento | em desenvolvimento |
| Loop contínuo e deploy | em desenvolvimento |

## Privacidade e segurança

- **Dados de contato mascarados:** e-mails e telefones dos clientes são trocados por marcadores antes do texto ir pro LLM.
- **LLM sem retenção:** todo pedido exige provedor com zero retenção de dados (ZDR) e o modelo rodando em bf16 ou fp8. Só são usados os modelos da lista configurada.
- **Defesa contra prompt injection:**
  - o e-mail vai cercado por uma marcação com código aleatório, novo a cada chamada;
  - o LLM tem um campo pra denunciar instruções suspeitas;
  - o código confere o resultado no e-mail original.
- **Acesso mínimo:** no Gmail, só leitura mais as labels do agente; no ERP, só leitura.
- **Segredos e dados reais fora do git:** segredos ficam só no `.env`, e e-mails reais de clientes só em `data/`. Os testes usam dados inventados.

## Requisitos

- Python 3.13 e [uv](https://docs.astral.sh/uv/)
- Conta Gmail com IMAP ativo e senha de app
- Chave do [OpenRouter](https://openrouter.ai), de preferência com teto de gasto

## Configuração

```bash
uv sync
cp .env.example .env
```

Preencha o `.env`:

| Variável | O que é |
|---|---|
| `OPENROUTER_API_KEY` | chave do OpenRouter |
| `LLM_MODELS` | modelos em ordem de uso, separados por vírgula; o próximo só é usado se o anterior falhar |
| `GMAIL_USER` | e-mail da loja |
| `GMAIL_APP_PASSWORD` | senha de app do Gmail |
| `POLL_INTERVAL_MINUTES` | intervalo entre as verificações da caixa de entrada |
| `PROCESS_EMAILS_SINCE` | data (AAAA-MM-DD) a partir da qual os e-mails são processados; os anteriores não são tocados |

## Comandos

```bash
uv run pytest                                     # testes automáticos, sem rede
uv run python scripts/evaluate_extraction.py      # avalia a extração com o LLM de verdade
```

A avaliação aceita `--model <id do OpenRouter>` e `--rounds <n>`. Ela sempre roda os casos inventados que estão no próprio script: cotação de fornecedor, aprovação de orçamento e tentativas de injeção. Os casos reais (`data/emails/` com o gabarito em `data/expected/`) só entram se existirem na máquina, porque não são versionados.

## Estrutura

```
src/budgetagent/
  settings.py      configuração lida do ambiente
  inbox/           Gmail (IMAP), filtro, leitura do e-mail, PDF → texto, texto limpo
  llm/             cliente do OpenRouter
  extraction/      molde do pedido, extração com o LLM, conferência
scripts/           avaliação da extração
tests/             testes automáticos com dados inventados
```

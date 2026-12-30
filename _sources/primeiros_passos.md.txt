# Primeiros passos

Este guia apresenta a instalação do SME Workflow SDK, a configuração de um workflow e a primeira integração utilizando decorators.

## Instalação

### Pré-requisitos

- Python 3.12 ou superior.
- Git.
- Acesso ao repositório do projeto.

### Instalar o SDK

Atualmente, a instalação do SDK deve ser realizada informando explicitamente a branch `homolog`, que é a branch padrão disponibilizada para instalação.

Execute o comando:

```bash
pip install git+https://github.com/prefeiturasp/SME-Workflow-SDK.git@homolog
```

Caso seja necessário instalar uma versão de outra branch, substitua `homolog` pelo nome da branch desejada:

```bash
pip install git+https://github.com/prefeiturasp/SME-Workflow-SDK.git@NOME_DA_BRANCH
```

```{note}
Futuramente, a instalação poderá ser realizada sem informar a branch, utilizando diretamente o repositório.
```

## Criar o arquivo de workflow

O SDK utiliza arquivos YAML para declarar os estados, as ações disponíveis e as transições permitidas.

Crie um arquivo chamado `workflow.yaml`:

```yaml
estados:
  rascunho:
    acoes:
      enviar_para_analise:
        proximo_estado: aguardando_analise
        terminal: false

  aguardando_analise:
    acoes:
      aprovar:
        proximo_estado: aprovado
        terminal: true

      reprovar:
        proximo_estado: reprovado
        terminal: true

      solicitar_ajustes:
        proximo_estado: em_ajuste
        terminal: false

  em_ajuste:
    acoes:
      reenviar_para_analise:
        proximo_estado: aguardando_analise
        terminal: false

  aprovado:
    acoes: null

  reprovado:
    acoes: null
```

### Entendendo o workflow

O exemplo representa o fluxo de uma solicitação que precisa passar por análise antes de receber uma decisão.

Os estados representam as etapas do processo:

- **rascunho:** solicitação ainda não enviada para análise.
- **aguardando_analise:** solicitação disponível para análise.
- **em_ajuste:** solicitação devolvida para correções.
- **aprovado:** solicitação aprovada, encerrando o workflow.
- **reprovado:** solicitação reprovada, encerrando o workflow.

As ações definem as transições permitidas:

| Estado atual | Ação | Próximo estado | Terminal |
|---|---|---|---|
| `rascunho` | `enviar_para_analise` | `aguardando_analise` | Não |
| `aguardando_analise` | `aprovar` | `aprovado` | Sim |
| `aguardando_analise` | `reprovar` | `reprovado` | Sim |
| `aguardando_analise` | `solicitar_ajustes` | `em_ajuste` | Não |
| `em_ajuste` | `reenviar_para_analise` | `aguardando_analise` | Não |

### Estrutura da configuração

| Campo | Descrição |
|---|---|
| `estados` | Define os estados disponíveis no workflow. |
| `acoes` | Define as ações permitidas para cada estado. |
| `proximo_estado` | Identifica o estado de destino da ação. |
| `terminal` | Indica se a transição conduz a um estado terminal. |

O campo `terminal` deve receber um valor booleano (`true` ou `false`).

Um estado terminal deve possuir `acoes: null`, indicando que não existem novas ações disponíveis.


## Declarar uma ação com decorator

O decorator `@workflow` associa um método da aplicação consumidora a um estado e a uma ação definidos no YAML. O SDK identifica automaticamente se o método decorado foi declarado com `def` ou `async def` e utiliza o wrapper correspondente.

### Método síncrono

Quando o método decorado e a regra de negócio são síncronos, utilize `def` e faça a chamada normalmente, sem `await`:

```python
from typing import Any

from sme_workflow_sdk.integracao import workflow


class SolicitacaoService:
    @workflow(estado="aguardando_analise", acao="aprovar")
    def aprovar(
        self,
        *,
        resultado_workflow: dict[str, Any],
        solicitacao_id: int,
    ) -> dict[str, Any]:
        executar_regra_negocio()
        return resultado_workflow


servico = SolicitacaoService()
resultado = servico.aprovar(
    estado=solicitacao.status,
    autor=str(usuario.id),
    solicitacao_id=solicitacao.id,
)
```

### Método assíncrono com regra de negócio síncrona

Um método `async def` também pode chamar uma função síncrona. Nesse caso, a regra de negócio é chamada normalmente, sem `await`, mas a chamada ao método decorado precisa ser aguardada:

```python
from typing import Any

from sme_workflow_sdk.integracao import workflow


class SolicitacaoService:
    @workflow(estado="aguardando_analise", acao="aprovar")
    async def aprovar(
        self,
        *,
        resultado_workflow: dict[str, Any],
        solicitacao_id: int,
    ) -> dict[str, Any]:
        executar_regra_negocio()
        return resultado_workflow


servico = SolicitacaoService()
resultado = await servico.aprovar(
    estado=solicitacao.status,
    autor=str(usuario.id),
    solicitacao_id=solicitacao.id,
)
```

### Método assíncrono com regra de negócio assíncrona

Quando a própria regra de negócio é assíncrona, utilize `await` para aguardá-la. A chamada ao método decorado também deve ser aguardada:

```python
from typing import Any

from sme_workflow_sdk.integracao import workflow


class SolicitacaoService:
    @workflow(estado="aguardando_analise", acao="aprovar")
    async def aprovar(
        self,
        *,
        resultado_workflow: dict[str, Any],
        solicitacao_id: int,
    ) -> dict[str, Any]:
        await executar_regra_negocio()
        return resultado_workflow


servico = SolicitacaoService()
resultado = await servico.aprovar(
    estado=solicitacao.status,
    autor=str(usuario.id),
    solicitacao_id=solicitacao.id,
)
```

> **Importante:** a forma de execução do método decorado depende de sua declaração (`def` ou `async def`), não de a regra de negócio chamada dentro dele ser síncrona ou assíncrona. Um método `async def` sempre é chamado com `await`, mesmo quando chama uma regra de negócio síncrona. Nesse caso, a função síncrona é executada diretamente e pode bloquear o event loop se realizar uma operação demorada ou bloqueante.

O decorator processa a transição antes de executar o método original. O resultado do motor é injetado pelo argumento `resultado_workflow`, que não deve ser informado na chamada. Os argumentos `estado` e `autor` são consumidos pelo decorator; a ação é obtida da declaração `@workflow`. Se ocorrer uma falha na validação ou no processamento da transição, a exceção é propagada e o método original não é executado.

## Inicializar o SDK

A aplicação consumidora precisa informar o caminho do arquivo YAML:

```python
from sme_workflow_sdk import configure

configure("workflow.yaml")
```

Durante a inicialização, o SDK carrega e valida a configuração YAML e disponibiliza o motor. Não verifica nesse momento se os estados e as ações declarados nos decorators estão presentes no YAML. A chamada de `configure()` não depende da importação prévia dos serviços. Entretanto, os módulos que contêm métodos decorados precisam ser importados pelo fluxo normal da aplicação para que os decorators sejam executados e registrem as declarações. O SDK não realiza descoberta ou importação automática desses módulos.

## Executar uma ação

Após inicializar o SDK e importar o módulo que contém o serviço, chame o método conforme sua declaração: métodos `def` são chamados normalmente; métodos `async def` devem ser aguardados com `await`.

O decorator solicita o processamento ao motor e disponibiliza o resultado ao método original. A aplicação pode utilizar `proximo_estado` para atualizar sua entidade:

```python
if resultado["sucesso"]:
    solicitacao.status = resultado["proximo_estado"]
    solicitacao.save()
```

```{important}
A persistência e o histórico permanecem sob responsabilidade da aplicação consumidora.
```

## Encerrar o runtime

Quando necessário:

```python
from sme_workflow_sdk import shutdown

shutdown()
```

## Próximos passos

- [Configurando o workflow](configurando_workflow.md)
- [Integrando com a aplicação](integrando_aplicacao.md)
- [Tratamento de exceções](tratamento_excecoes.md)
- [Referência da API](api/index.rst)

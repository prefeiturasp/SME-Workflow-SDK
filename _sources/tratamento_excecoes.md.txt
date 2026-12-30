# Tratamento de exceções

O SME Workflow SDK utiliza exceções específicas para indicar problemas na leitura e validação da configuração, nas declarações dos decorators, na inicialização do runtime e no processamento das transições.

A aplicação consumidora é responsável por tratar essas exceções e decidir como apresentar ou registrar cada falha. Evite expor mensagens internas ou detalhes técnicos do SDK diretamente ao usuário final.

## 1. Categorias de exceções

As exceções estão organizadas em módulos conforme o contexto em que são utilizadas. As classes não compartilham uma única exceção-base: cada grupo possui suas próprias classes-base ou deriva diretamente de `Exception` ou `ValueError`.

### Exceções de configuração

Estão relacionadas à localização, leitura e validação do arquivo YAML utilizado para definir o workflow.

| Exceção | Situação |
|---|---|
| `ArquivoNaoEncontradoError` | O arquivo de configuração não foi encontrado ou não pôde ser acessado. |
| `FormatoInvalidoError` | A extensão ou a estrutura YAML do arquivo é inválida. |
| `ConfiguracaoInvalidaError` | O conteúdo carregado não possui a estrutura esperada. |
| `EstadoInvalidoError` | Um estado possui nome, estrutura ou referência inválida durante a validação da configuração ou do estado solicitado. |
| `AcaoInvalidaError` | Uma ação possui nome, estrutura ou transição inválida, ou não está disponível para o estado atual. |

`ArquivoNaoEncontradoError` e `FormatoInvalidoError` derivam de `LeitorWorkflowError`. `ConfiguracaoInvalidaError` também pertence ao grupo de leitura/validação da configuração. `EstadoInvalidoError` e `AcaoInvalidaError` derivam de `ValidadorWorkflowError`.

Consulte `sme_workflow_sdk.excecoes.configuracao` para conhecer essas exceções.

### Exceções de workflow

Estão relacionadas à consistência da transição solicitada.

| Exceção | Situação |
|---|---|
| `TransicaoInvalidaError` | A transição não atende às regras de consistência, por exemplo, quando o próximo estado não está configurado, o campo `terminal` não é booleano ou uma transição não terminal aponta para o próprio estado atual. |

Essa exceção está definida em `sme_workflow_sdk.excecoes.workflow`.

### Exceções de domínio

| Exceção | Situação |
|---|---|
| `ValidacaoDominioError` | Um dado utilizado na execução ou no resultado não atende às regras de validação do domínio, como autor vazio ou dados inválidos do resultado. |

Essa exceção está definida em `sme_workflow_sdk.excecoes.base` e é utilizada, entre outros pontos, na validação de `ContextoExecucao` e `ResultadoWorkflow`.

### Exceções de integração

Estão relacionadas à declaração e à utilização do decorator `@workflow`.

| Exceção | Situação |
|---|---|
| `DeclaracaoWorkflowInvalidaError` | O estado ou a ação declarados são inválidos, ou o decorator foi aplicado a um objeto não chamável. |
| `AcaoDuplicadaError` | Outro método já foi registrado para a mesma combinação de estado e ação. |
| `EstadoWorkflowIncompativelError` | O estado informado na chamada do método decorado é diferente do estado declarado no decorator. |

Essas exceções estão definidas em `sme_workflow_sdk.excecoes.integracao`. A duplicidade é verificada no momento em que o método decorado é registrado. A compatibilidade do estado é verificada quando o método decorado é chamado.

A inicialização do runtime não compara as declarações dos decorators com o conteúdo do YAML. A compatibilidade entre o estado/ação declarados e as transições configuradas é verificada quando a transição é processada.

## 2. Falhas no processamento

O SDK disponibiliza duas formas de solicitar o processamento de uma transição:

- chamar diretamente `processar_transicao()`;
- utilizar um método decorado com `@workflow`, que solicita o processamento automaticamente antes de executar o método original.

Em ambos os casos, as falhas de validação e processamento são sinalizadas por exceções. **O método `processar_transicao()` não retorna um dicionário de falha:** quando conclui o processamento com sucesso, retorna um dicionário com `sucesso=True`; quando ocorre uma falha, propaga a exceção correspondente.

### 2.1. Processamento direto

A aplicação pode chamar a função pública `processar_transicao()` e tratar as exceções conforme a situação:

```python
from sme_workflow_sdk import processar_transicao
from sme_workflow_sdk.excecoes import (
    AcaoInvalidaError,
    EstadoInvalidoError,
    TransicaoInvalidaError,
    ValidacaoDominioError,
)

try:
    resultado = processar_transicao(
        estado="aguardando_analise",
        acao="aprovar",
        autor="usuario_sistema",
    )
except EstadoInvalidoError:
    # O estado atual não existe na configuração.
    raise
except AcaoInvalidaError:
    # A ação não está disponível para o estado atual.
    raise
except TransicaoInvalidaError:
    # A transição configurada não atende às regras de consistência.
    raise
except ValidacaoDominioError:
    # Os dados do contexto ou do resultado não atendem às validações.
    raise
```

Quando a chamada termina com sucesso, `resultado` é um dicionário que contém, entre outros dados, `sucesso`, `estado_anterior`, `acao`, `proximo_estado`, `terminal`, `identificador`, `autor`, `inicio`, `fim` e `mensagem`. Os campos de data e hora permanecem como objetos `datetime`.

A aplicação consumidora deve utilizar `proximo_estado` para atualizar sua própria entidade e realizar a persistência. O motor não altera o estado persistido nem executa as regras de negócio da aplicação.

### 2.2. Processamento por meio do decorator `@workflow`

Quando um método é decorado, a transição é processada automaticamente antes da execução do método original:

```python
from typing import Any

from sme_workflow_sdk import workflow


class SolicitacaoService:
    @workflow(estado="aberto", acao="aprovar")
    def aprovar(
        self,
        *,
        resultado_workflow: dict[str, Any],
        solicitacao: dict[str, Any],
    ) -> None:
        solicitacao["status"] = resultado_workflow["proximo_estado"]


servico = SolicitacaoService()
servico.aprovar(
    estado=solicitacao["status"],
    autor=str(usuario.id),
    solicitacao=solicitacao,
)
```

Na chamada do método decorado:

- `estado` deve ser informado e precisa corresponder ao estado declarado no decorator;
- `autor` identifica quem solicitou a transição;
- `acao` é definida na declaração do decorator e não deve ser informada novamente;
- `resultado_workflow` é injetado pelo decorator e não deve ser informado pela aplicação.

Se o estado recebido for diferente do estado declarado, será lançada `EstadoWorkflowIncompativelError`. Se `acao` ou `resultado_workflow` forem informados manualmente, será lançada `TypeError`. Se o runtime não estiver inicializado, será lançada `RuntimeError`.

Se o processamento da transição lançar uma exceção, ela será propagada ao chamador e o método original não será executado. Quando a transição é processada com sucesso, o decorator injeta o dicionário `resultado_workflow` no método original e retorna o valor produzido por esse método.

O decorator mantém uma verificação defensiva para o caso de o motor retornar um resultado com `sucesso=False`. Na implementação atual de `MotorWorkflow.processar_transicao()`, as falhas são lançadas como exceções e o retorno normal contém `sucesso=True`.

O decorator aceita métodos síncronos (`def`) e assíncronos (`async def`). No método síncrono, as exceções do processamento e da execução do método original são propagadas diretamente ao chamador. No método assíncrono, essas exceções são propagadas quando a coroutine retornada pelo método decorado é aguardada com `await`. A aplicação deve, portanto, tratar a chamada assíncrona dentro do fluxo assíncrono que a executa.

O SDK não cria nem gerencia um event loop. Quando um método `async def` for executado por um mecanismo que não aguarda coroutines, a aplicação consumidora deverá fornecer a integração necessária para executar e aguardar a coroutine. Isso também se aplica ao uso de Celery: o decorator não transforma a função em uma tarefa Celery e não substitui a integração entre o worker e o mecanismo assíncrono.

## 3. Tratando falhas na inicialização

A inicialização é realizada por `configure()`. Ela carrega e valida o YAML e, em seguida, cria a instância do motor. Uma falha durante qualquer uma dessas etapas é propagada ao chamador; o runtime não deve ser utilizado como se estivesse inicializado.

Exemplo:

```python
from sme_workflow_sdk import configure
from sme_workflow_sdk.excecoes import (
    AcaoInvalidaError,
    ArquivoNaoEncontradoError,
    ConfiguracaoInvalidaError,
    EstadoInvalidoError,
    FormatoInvalidoError,
)

try:
    configure("workflow.yaml")
except ArquivoNaoEncontradoError:
    # Tratar arquivo ausente ou inacessível.
    raise
except FormatoInvalidoError:
    # Tratar extensão ou conteúdo YAML em formato inválido.
    raise
except ConfiguracaoInvalidaError:
    # Tratar estrutura de configuração inválida.
    raise
except EstadoInvalidoError:
    # Tratar estado ou referência inválida na configuração.
    raise
except AcaoInvalidaError:
    # Tratar ação ou transição inconsistente na configuração.
    raise
```

Se o runtime já estiver inicializado com outro caminho de configuração, `configure()` lança `RuntimeError`. Uma nova chamada com o mesmo caminho é idempotente e não cria outra instância do motor.

## 4. Runtime não inicializado

As funções `get_workflow()` e `processar_transicao()` dependem de um runtime previamente inicializado por `configure()`. Se forem chamadas antes da inicialização, `get_workflow()` lança `RuntimeError`, que é propagada por `processar_transicao()` e também pelo decorator `@workflow`.

Inicialize o SDK durante a preparação da aplicação, antes de disponibilizar operações que dependam do workflow. Ao executar `shutdown()`, a referência global ao motor é removida; chamadas posteriores exigem uma nova inicialização.

## 5. Boas práticas

- Inicialize o SDK antes de processar transições.
- Garanta que os módulos que contêm métodos decorados sejam importados pela aplicação para que suas declarações sejam registradas.
- Capture exceções específicas quando a aplicação precisar tratar cada causa de forma diferente.
- Não interprete uma falha como um dicionário com `sucesso=False`: no comportamento atual, falhas de validação e processamento são comunicadas por exceções.
- Registre informações suficientes para investigar a falha, sem expor detalhes internos ao usuário final.
- Atualize e persista o estado da entidade na aplicação consumidora somente depois que o processamento da transição e as regras de negócio necessárias forem concluídos.
- Mantenha o tratamento e a apresentação das falhas sob responsabilidade da aplicação consumidora.

## 6. Referência da API

Para consultar a hierarquia e a implementação das exceções disponibilizadas pelo SDK, acesse a [Referência da API — Exceções](api/excecoes.rst).

Consulte também:

- [Primeiros passos](primeiros_passos.md)
- [Configurando o workflow](configurando_workflow.md)
- [Integrando com a aplicação](integrando_aplicacao.md)
